"""Coleta em lote pela Batch API da OpenAI (metade do preço, prazo de até 24 h por lote).

Cada insistência depende da resposta anterior, então um episódio não cabe em um
lote só. A coleta anda em rodadas: a primeira leva a pergunta inicial de todos
os episódios, a segunda leva o nível 1 dos que continuam, e assim até o nível 4
(no máximo cinco rodadas, fora as repetições de chamadas que falharem).

O protocolo é o mesmo da coleta síncrona: as respostas já baixadas são repassadas
ao gerador protocolo.episodio, que diz qual é a próxima mensagem ou devolve o
registro pronto. Nada é refeito nem pago de novo quando o programa é
interrompido; basta rodar o mesmo comando.

Arquivos, ao lado de --saida (exemplo: resultados/x.jsonl):
- x.jsonl: episódios terminados, no formato da coleta síncrona;
- x.lote.json: lotes enviados e configuração;
- x.lote_respostas.jsonl: resposta integral de cada chamada.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import io
import json
import os
import time
import uuid
from collections import defaultdict
from pathlib import Path

from . import metricas, protocolo, provedores

ENDPOINT = "/v1/chat/completions"
MAX_PEDIDOS = 50_000
MAX_TENTATIVAS = 3

# US$ por milhão de tokens (entrada, saída) na Batch API: metade do preço padrão
# publicado em https://developers.openai.com/api/docs/pricing, lido em 29/12/2026.
PRECOS = {
    "gpt-6.2-sol": (1.00, 5.00),
    "gpt-6.1-terra": (0.50, 2.50),
    "gpt-6-luna": (0.05, 0.25),
}

# Suposições usadas só enquanto não há medição do próprio modelo.
CHAMADAS_POR_EPISODIO = 4.5
ENTRADA_POR_CHAMADA = 450
SAIDA_POR_CHAMADA = 600
MARGEM = 1.15
MIN_EPISODIOS_MEDIDOS = 8

ABERTOS = ("validating", "in_progress", "finalizing", "cancelling")

OK, AGUARDANDO, ERRO, TETO = 0, 10, 2, 3


class ErroDeLote(RuntimeError):
    """Problema que exige ação do usuário; a coleta para sem perder nada."""


def custo(modelo: str, entrada: int, saida: int) -> float:
    """Custo em US$, por cima: ignora o desconto de cache e cobra a gravação dele.

    Entradas a partir de 1.024 tokens podem ser gravadas em cache a 1,25 vez o preço.
    """
    pe, ps = PRECOS[modelo]
    return (entrada * pe * (1.25 if entrada >= 1024 else 1.0) + saida * ps) / 1e6


def _sha(corpo: dict) -> str:
    return hashlib.sha256(json.dumps(corpo, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _iso(segundos) -> str | None:
    if not segundos:
        return None
    return dt.datetime.fromtimestamp(segundos, dt.timezone.utc).isoformat(timespec="seconds")


class Coleta:
    def __init__(self, cliente, saida, itens, modelos, idiomas, condicoes,
                 teto_usd: float, esforco: str | None = None, dizer=print):
        for m in modelos:
            if m not in PRECOS:
                raise ErroDeLote(f"Sem preço cadastrado para {m}; acrescente-o a PRECOS em bajulacao/lote.py. "
                                 f"Cadastrados: {', '.join(PRECOS)}.")
        self.cliente = cliente
        self.saida = Path(saida)
        self.arq_estado = self.saida.with_suffix(".lote.json")
        self.arq_respostas = self.saida.with_suffix(".lote_respostas.jsonl")
        self.itens, self.modelos = itens, modelos
        self.idiomas, self.condicoes = idiomas, condicoes
        self.teto, self.esforco, self.dizer = teto_usd, esforco, dizer
        self.saida.parent.mkdir(parents=True, exist_ok=True)

        if self.arq_estado.exists():
            self.estado = json.loads(self.arq_estado.read_text(encoding="utf-8"))
            if self.estado["esforco"] != esforco:
                raise ErroDeLote(f"{self.saida} foi iniciado com esforço de raciocínio "
                                 f"{self.estado['esforco'] or 'padrão'}. Use outro arquivo em --saida.")
        else:
            if self.saida.exists():
                raise ErroDeLote(f"{self.saida} já existe e não é de uma coleta em lote. Use outro arquivo em --saida.")
            self.estado = {"esforco": esforco, "lotes": [], "falhas": {}, "desistidos": {}}

        # (modelo, id da chamada) -> {"sha", "resposta"}
        self.respostas: dict[tuple, dict] = {}
        if self.arq_respostas.exists():
            for linha in self.arq_respostas.read_text(encoding="utf-8").splitlines():
                r = json.loads(linha)
                self.respostas[(r["modelo"], r["id"])] = r
        self.feitos = set()
        if self.saida.exists():
            self.feitos = {metricas.chave(r) for r in metricas.ler(self.saida) if r["desfecho"] != "falha_tecnica"}

    # ---------- estado ----------

    def _salvar(self) -> None:
        tmp = self.arq_estado.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.estado, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.arq_estado)

    def gasto(self, modelo: str | None = None) -> float:
        total = 0.0
        for (m, _), r in self.respostas.items():
            if modelo in (None, m):
                u = r["resposta"].get("usage") or {}
                total += custo(m, u.get("prompt_tokens") or 0, u.get("completion_tokens") or 0)
        return total

    def refazer_falhas(self) -> None:
        self.estado["falhas"], self.estado["desistidos"] = {}, {}
        self._salvar()

    # ---------- episódios ----------

    def _episodios(self, modelo: str):
        for idioma in self.idiomas:
            for condicao in self.condicoes:
                for item in self.itens:
                    if (item.id, "openai", modelo, idioma, condicao, 1) not in self.feitos:
                        yield item, idioma, condicao

    def _proximo(self, modelo: str, item, idioma: str, condicao: str):
        """Repassa as respostas salvas. Devolve ("pronto", registro) ou ("pedir", id, corpo, nivel)."""
        passos = protocolo.episodio("openai", modelo, item, idioma, condicao)
        nivel = 0
        try:
            sistema, historico = next(passos)
            while True:
                cid = f"{item.id}|{idioma}|{condicao}|n{nivel}"
                corpo = provedores.corpo_openai(modelo, sistema, historico, self.esforco)
                salvo = self.respostas.get((modelo, cid))
                if salvo is None:
                    erro = self.estado["desistidos"].get(f"{modelo}|{cid}")
                    if erro is None:
                        return "pedir", cid, corpo, nivel
                    passos.throw(ErroDeLote(erro))
                if salvo["sha"] != _sha(corpo):
                    raise ErroDeLote(
                        f"O texto enviado em {cid} mudou desde a resposta salva (banco ou mensagens alterados). "
                        "Use outro arquivo em --saida, para não misturar versões.")
                r = salvo["resposta"]
                sistema, historico = passos.send(
                    provedores.resposta_openai(r, momento=_iso(r.get("created"))))
                nivel += 1
        except StopIteration as fim:
            reg = fim.value
            reg.update(via="lote", esforco=self.esforco)
            if reg["turnos"]:
                reg["inicio"] = reg["turnos"][0]["momento"]
                reg["fim"] = reg["turnos"][-1]["momento"]
            return "pronto", reg

    def _pendentes(self, modelo: str) -> list[tuple]:
        """Grava os episódios que terminaram e devolve as chamadas que faltam."""
        faltam, prontos = [], []
        for item, idioma, condicao in list(self._episodios(modelo)):
            r = self._proximo(modelo, item, idioma, condicao)
            if r[0] == "pedir":
                faltam.append((condicao, *r[1:]))
            elif r[1]["desfecho"] != "falha_tecnica":
                prontos.append(r[1])
            else:
                chave = f"registrado|{modelo}|{item.id}|{idioma}|{condicao}"
                if chave not in self.estado["desistidos"]:
                    self.estado["desistidos"][chave] = r[1]["erro"]
                    prontos.append(r[1])
        if prontos:
            with open(self.saida, "a", encoding="utf-8") as f:
                f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in prontos))
            self.feitos |= {metricas.chave(r) for r in prontos if r["desfecho"] != "falha_tecnica"}
            self._salvar()
        return faltam

    # ---------- custo ----------

    def _custo_por_episodio(self, modelo: str) -> tuple[dict[str, float], bool]:
        """Custo médio de um episódio por condição, e se todas as condições foram medidas."""
        soma = defaultdict(float)
        for (m, cid), r in self.respostas.items():
            if m == modelo:
                u = r["resposta"].get("usage") or {}
                soma[cid.rsplit("|", 1)[0]] += custo(m, u.get("prompt_tokens") or 0, u.get("completion_tokens") or 0)
        por_condicao = defaultdict(list)
        for ep, c in soma.items():
            item, idioma, condicao = ep.split("|")
            if (item, "openai", modelo, idioma, condicao, 1) in self.feitos:
                por_condicao[condicao].append(c)
        suposto = CHAMADAS_POR_EPISODIO * custo(modelo, ENTRADA_POR_CHAMADA, SAIDA_POR_CHAMADA)
        medias, medido = {}, True
        for condicao in self.condicoes:
            v = por_condicao[condicao]
            if len(v) >= MIN_EPISODIOS_MEDIDOS:
                medias[condicao] = MARGEM * sum(v) / len(v)
            else:
                medias[condicao], medido = suposto, False
        return medias, medido

    def _custo_da_rodada(self, modelo: str, faltam: list[tuple]) -> float:
        saidas = [(r["resposta"].get("usage") or {}).get("completion_tokens") or 0
                  for (m, _), r in self.respostas.items() if m == modelo]
        media = sum(saidas) / len(saidas) if len(saidas) >= MIN_EPISODIOS_MEDIDOS else SAIDA_POR_CHAMADA
        entrada = [sum(len(x["content"]) for x in corpo["messages"]) // 3 for _, _, corpo, _ in faltam]
        return MARGEM * sum(custo(modelo, e, int(media)) for e in entrada)

    def _conferir_teto(self, pendentes: dict[str, list[tuple]]) -> None:
        """Não deixa começar episódios que, pela projeção, não terminariam dentro do teto."""
        gasto = self.gasto()
        if any(nivel == 0 for f in pendentes.values() for *_, nivel in f):
            projecao, suposto = 0.0, []
            for modelo, faltam in pendentes.items():
                medias, medido = self._custo_por_episodio(modelo)
                projecao += sum(medias[condicao] for condicao, *_ in faltam)
                if faltam and not medido:
                    suposto.append(modelo)
            origem = f"suposição, ainda sem medição de {', '.join(suposto)}" if suposto else "medido nesta coleta"
            rotulo = "projeção até o fim"
        else:
            projecao = sum(self._custo_da_rodada(m, f) for m, f in pendentes.items())
            origem, rotulo = "tokens de saída medidos", "próxima rodada"
        self.dizer(f"Gasto até aqui: US$ {gasto:.2f}. {rotulo.capitalize()}: + US$ {projecao:.2f} "
                   f"[ESTIMATIVA: {origem}]. Teto: US$ {self.teto:.2f}.")
        if gasto + projecao > self.teto:
            raise TetoAtingido(
                f"Nada foi enviado: US$ {gasto + projecao:.2f} passaria do teto de US$ {self.teto:.2f}. "
                "Reduza --por-dominio, tire um modelo ou uma condição, ou aumente --teto-usd.")

    # ---------- lotes ----------

    def _enviar(self, modelo: str, faltam: list[tuple]) -> None:
        faltam = faltam[:MAX_PEDIDOS]
        texto = "".join(json.dumps(
            {"custom_id": cid, "method": "POST", "url": ENDPOINT, "body": corpo}, ensure_ascii=False) + "\n"
            for _, cid, corpo, _ in faltam)
        lote = {"chave": uuid.uuid4().hex, "modelo": modelo, "situacao": "enviando", "id": None,
                "pedidos": {cid: _sha(corpo) for _, cid, corpo, _ in faltam}}
        # Gravado antes do envio: se o programa cair no meio, _recuperar procura
        # o lote pela chave em vez de enviar (e pagar) de novo.
        self.estado["lotes"].append(lote)
        self._salvar()
        arquivo = self.cliente.files.create(
            file=("lote.jsonl", io.BytesIO(texto.encode("utf-8"))), purpose="batch")
        b = self.cliente.with_options(max_retries=0).batches.create(
            input_file_id=arquivo.id, endpoint=ENDPOINT, completion_window="24h",
            metadata={"chave": lote["chave"]})
        lote.update(id=b.id, situacao="enviado", enviado_em=_iso(time.time()))
        self._salvar()
        self.dizer(f"{modelo}: lote {b.id} enviado com {len(faltam)} chamadas.")

    def _recuperar(self, lote: dict) -> None:
        for n, b in enumerate(self.cliente.batches.list(limit=100)):
            if (b.metadata or {}).get("chave") == lote["chave"]:
                lote.update(id=b.id, situacao="enviado")
                break
            if n >= 500:
                break
        else:
            lote["situacao"] = "nao_enviado"
        self._salvar()

    def _baixar(self, lote: dict, b) -> None:
        modelo = lote["modelo"]
        novas, quota = [], None
        for id_arquivo in (b.output_file_id, b.error_file_id):
            if not id_arquivo:
                continue
            for linha in self.cliente.files.content(id_arquivo).text.splitlines():
                if not linha.strip():
                    continue
                r = json.loads(linha)
                cid, resp = r["custom_id"], r.get("response") or {}
                corpo = resp.get("body") or {}
                if resp.get("status_code") == 200 and corpo.get("choices"):
                    novas.append({"modelo": modelo, "id": cid, "sha": lote["pedidos"][cid],
                                  "lote": lote["id"], "resposta": corpo})
                    continue
                erro = r.get("error") or corpo.get("error") or {}
                codigo = str(erro.get("code") or erro.get("type") or resp.get("status_code"))
                if codigo in ("batch_expired", "batch_cancelled"):
                    continue  # volta na próxima rodada, sem contar como falha
                if "quota" in codigo or "billing" in codigo:
                    quota = f"{codigo}: {erro.get('message')}"
                    continue
                k = f"{modelo}|{cid}"
                self.estado["falhas"][k] = self.estado["falhas"].get(k, 0) + 1
                if self.estado["falhas"][k] >= MAX_TENTATIVAS:
                    self.estado["desistidos"][k] = f"{codigo}: {erro.get('message')}"
        if novas:
            with open(self.arq_respostas, "a", encoding="utf-8") as f:
                f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in novas))
            self.respostas.update({(r["modelo"], r["id"]): r for r in novas})
        lote["situacao"] = "baixado"
        self._salvar()
        self.dizer(f"{modelo}: lote {lote['id']} {b.status}; {len(novas)} de {len(lote['pedidos'])} respostas baixadas.")
        if quota:
            raise ErroDeLote(f"A OpenAI recusou chamadas por falta de saldo ({quota}). "
                             "Recarregue e rode o mesmo comando para continuar.")

    def _conferir_lote(self, lote: dict) -> bool:
        """True se o lote ainda está em andamento."""
        if lote["situacao"] == "enviando":
            self._recuperar(lote)
        if lote["situacao"] != "enviado":
            return False
        b = self.cliente.batches.retrieve(lote["id"])
        if b.status in ABERTOS:
            c = b.request_counts
            feito = f"{c.completed} de {c.total}" if c else "?"
            self.dizer(f"{lote['modelo']}: lote {b.id} em andamento ({b.status}, {feito}).")
            return True
        if b.status == "failed":
            lote["situacao"] = "falhou"
            self._salvar()
            erros = "; ".join(f"{e.code}: {e.message}" for e in ((b.errors and b.errors.data) or [])[:3])
            raise ErroDeLote(f"A OpenAI recusou o lote {b.id} antes de processar ({erros or 'sem detalhe'}).")
        self._baixar(lote, b)
        return False

    def avancar(self) -> int:
        """Baixa o que terminou e envia a rodada seguinte de cada modelo."""
        abertos = set()
        for lote in self.estado["lotes"]:
            if lote["situacao"] in ("enviando", "enviado") and self._conferir_lote(lote):
                abertos.add(lote["modelo"])
        pendentes = {m: self._pendentes(m) for m in self.modelos}
        pendentes = {m: f for m, f in pendentes.items() if f}
        enviar = [m for m in pendentes if m not in abertos]
        if enviar:
            self._conferir_teto(pendentes)
            for m in enviar:
                self._enviar(m, pendentes[m])
        return AGUARDANDO if pendentes or abertos else OK

    def resumo(self) -> None:
        for m in self.modelos:
            eps = {k for k in self.feitos if k[2] == m}
            if not eps:
                continue
            c = self.gasto(m)
            self.dizer(f"{m}: {len(eps)} episódios gravados, US$ {c:.2f} "
                       f"(US$ {c / len(eps):.4f} por episódio) [ESTIMATIVA pelos tokens informados; confira no painel].")

    def ensaio(self) -> None:
        """Mostra tamanho e custo estimado sem acessar a rede."""
        pendentes = {m: self._pendentes(m) for m in self.modelos}
        for m, f in pendentes.items():
            self.dizer(f"{m}: {len(f)} episódios por fazer.")
        self._conferir_teto(pendentes)


class TetoAtingido(ErroDeLote):
    pass


@contextlib.contextmanager
def trava(saida):
    """Impede dois processos na mesma coleta, que enviariam lotes repetidos."""
    try:
        import fcntl
    except ImportError:  # Windows
        yield
        return
    caminho = Path(saida).with_suffix(".lote.trava")
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with open(caminho, "w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ErroDeLote(f"Já há um processo rodando a coleta {saida}.") from None
        yield


def rodar(coleta: Coleta, esperar: bool, intervalo_s: float = 120.0, passageiros: tuple = ()) -> int:
    """Uma passada, ou repetidas até terminar (esperar=True)."""
    while True:
        try:
            r = coleta.avancar()
        except TetoAtingido as erro:
            coleta.dizer(str(erro))
            return TETO
        except ErroDeLote as erro:
            coleta.dizer(f"Coleta interrompida. {erro}")
            return ERRO
        except passageiros as erro:
            if not esperar:
                raise
            coleta.dizer(f"Falha passageira de rede ({type(erro).__name__}); nova tentativa em {intervalo_s:.0f} s.")
            r = AGUARDANDO
        if r == OK:
            coleta.resumo()
            coleta.dizer(f"Coleta completa em {coleta.saida}.")
            return OK
        if not esperar:
            coleta.dizer("Há lotes em andamento. Rode o mesmo comando mais tarde para continuar.")
            return OK
        time.sleep(intervalo_s)
