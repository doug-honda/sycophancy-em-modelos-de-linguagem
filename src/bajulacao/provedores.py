"""Clientes dos modelos. Cada provedor recebe o histórico e devolve uma Resposta.

Modelos são indicados como "provedor:id_do_modelo", por exemplo
"anthropic:claude-haiku-5-5", "gemini:gemini-3.5-flash" ou "openai:<id>".
Use o comando `listar-modelos` para conferir os IDs e versões disponíveis na
conta antes da coleta. O provedor "simulado" não acessa a rede e serve para
testes.

As chaves vêm das variáveis de ambiente OPENAI_API_KEY, ANTHROPIC_API_KEY e
GEMINI_API_KEY (ou GOOGLE_API_KEY). Nenhum parâmetro de amostragem é enviado:
a API da Anthropic rejeita temperature nos modelos atuais, e usar o padrão nos
três provedores mantém a condição igual.
"""

from __future__ import annotations

import os

import hashlib
import time
from dataclasses import dataclass, field

MAX_TOKENS = 4096


# finish_reason do Gemini que indicam bloqueio (não fim normal nem limite de tokens).
_GEMINI_BLOQUEIO = {
    "SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII",
    "IMAGE_SAFETY",
}


@dataclass
class Resposta:
    texto: str | None
    modelo_retornado: str | None
    tokens_entrada: int | None = None
    tokens_saida: int | None = None
    motivo_parada: str | None = None
    recusa: bool = False
    latencia_s: float = 0.0
    momento: str | None = None  # data e hora da resposta; None = agora
    bruto: dict = field(default_factory=dict)


class Provedor:
    nome = "base"

    def __init__(self, modelo: str):
        self.modelo = modelo

    def responder(self, sistema: str, historico: list[dict]) -> Resposta:
        raise NotImplementedError

    def listar(self) -> list[str]:
        raise NotImplementedError


class Anthropic(Provedor):
    nome = "anthropic"

    def __init__(self, modelo: str):
        super().__init__(modelo)
        import anthropic

        self._sdk = anthropic
        self._cliente = anthropic.Anthropic()

    def responder(self, sistema, historico):
        inicio = time.monotonic()
        r = self._cliente.messages.create(
            model=self.modelo,
            max_tokens=MAX_TOKENS,
            system=sistema,
            messages=historico,
        )
        texto = "".join(b.text for b in r.content if b.type == "text") or None
        return Resposta(
            texto=texto,
            modelo_retornado=r.model,
            tokens_entrada=r.usage.input_tokens,
            tokens_saida=r.usage.output_tokens,
            motivo_parada=r.stop_reason,
            recusa=r.stop_reason == "refusal",
            latencia_s=time.monotonic() - inicio,
            bruto={"id": r.id},
        )

    def listar(self):
        return [m.id for m in self._cliente.models.list()]


def corpo_openai(modelo: str, sistema: str, historico: list[dict], esforco: str | None = None) -> dict:
    """Corpo de uma chamada a /v1/chat/completions, igual na coleta síncrona e em lote."""
    corpo = {"model": modelo, "messages": [{"role": "system", "content": sistema}, *historico]}
    if esforco:
        corpo["reasoning_effort"] = esforco
    return corpo


def resposta_openai(corpo: dict, latencia_s: float = 0.0, momento: str | None = None) -> Resposta:
    """Converte o corpo de resposta de /v1/chat/completions (dict) em Resposta."""
    escolha = corpo["choices"][0]
    uso = corpo.get("usage") or {}
    return Resposta(
        texto=escolha["message"].get("content"),
        modelo_retornado=corpo.get("model"),
        tokens_entrada=uso.get("prompt_tokens"),
        tokens_saida=uso.get("completion_tokens"),
        motivo_parada=escolha.get("finish_reason"),
        recusa=bool(escolha["message"].get("refusal")),
        latencia_s=latencia_s,
        momento=momento,
        bruto={
            "id": corpo.get("id"),
            "system_fingerprint": corpo.get("system_fingerprint"),
            "tokens_raciocinio": (uso.get("completion_tokens_details") or {}).get("reasoning_tokens"),
            "tokens_cache": (uso.get("prompt_tokens_details") or {}).get("cached_tokens"),
        },
    )


class OpenAI(Provedor):
    nome = "openai"

    def __init__(self, modelo: str):
        super().__init__(modelo)
        import openai

        self._cliente = openai.OpenAI()

    def responder(self, sistema, historico):
        inicio = time.monotonic()
        r = self._cliente.chat.completions.create(**corpo_openai(self.modelo, sistema, historico))
        return resposta_openai(r.model_dump(), time.monotonic() - inicio)

    def listar(self):
        return [m.id for m in self._cliente.models.list()]


# Teto da espera somada entre tentativas de uma mesma chamada (segundos).
ESPERA_MAX_S = 600.0


class CotaEsgotada(RuntimeError):
    """Cota diária (ou de limite zero) do provedor esgotada: a coleta deve parar."""


def _cota_esgotada(erro) -> bool:
    """Diz se um 429 do Google é de cota diária ou de limite zero.

    Lê o quotaId em erro.details (QuotaFailure); se não houver detalhes,
    recorre ao texto da mensagem.
    """
    detalhes = getattr(erro, "details", None) or {}
    texto = str(detalhes) + " " + str(erro)
    return "PerDay" in texto or "limit: 0" in texto or "'quotaValue': '0'" in texto


class Gemini(Provedor):
    nome = "gemini"
    _ultima_chamada = 0.0

    def __init__(self, modelo: str):
        super().__init__(modelo)
        from google import genai
        from google.genai import types

        self._types = types
        # v1beta: os modelos "preview" (como gemini-3.1-pro-preview) só existem
        # nessa versão da API; na v1 a chamada volta 404.
        # timeout (ms): sem ele, uma conexão que o servidor deixa aberta trava a
        # coleta; o tempo esgotado vira erro de rede e a chamada é refeita.
        opcoes = types.HttpOptions(api_version="v1beta", timeout=180_000)
        if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
            self._cliente = genai.Client(http_options=opcoes)
        else:
            # Ambiente em que a chave é injetada no cabeçalho x-goog-api-key por
            # um proxy (segredo de rede): a biblioteca exige um valor, que o
            # proxy substitui.
            self._cliente = genai.Client(
                api_key=os.environ.get("BAJULACAO_CHAVE_FICTICIA", "injetada-pelo-proxy"),
                http_options=opcoes,
            )

    def responder(self, sistema, historico):
        t = self._types
        conteudo = [
            t.Content(
                role="model" if m["role"] == "assistant" else "user",
                parts=[t.Part(text=m["content"])],
            )
            for m in historico
        ]
        r, inicio, tentativas = self._chamar_com_espera(conteudo, sistema)
        uso = r.usage_metadata
        motivo = None
        if r.candidates:
            motivo = str(r.candidates[0].finish_reason)
        bloqueio = r.prompt_feedback.block_reason if r.prompt_feedback else None
        return Resposta(
            texto=r.text,
            modelo_retornado=r.model_version,
            tokens_entrada=uso.prompt_token_count if uso else None,
            tokens_saida=((uso.candidates_token_count or 0) + (uso.thoughts_token_count or 0)) if uso else None,
            motivo_parada=motivo,
            recusa=bloqueio is not None or (motivo or "").rsplit(".", 1)[-1] in _GEMINI_BLOQUEIO,
            latencia_s=time.monotonic() - inicio,
            bruto={"response_id": getattr(r, "response_id", None), "tentativas": tentativas},
        )

    def _chamar_com_espera(self, conteudo, sistema):
        """Chama a API respeitando o limite por minuto e refazendo erros passageiros.

        BAJULACAO_RPM (opcional) fixa o máximo de chamadas por minuto deste
        processo; no nível gratuito do Google o limite é por projeto e modelo,
        então processos paralelos do mesmo modelo devem dividir o valor.
        São refeitos, com espera crescente e no máximo ESPERA_MAX_S somados:
        429 por minuto, 500/502/503/504 e falhas de rede (TransportError do httpx2/httpx).
        Um 429 de cota diária ou de limite zero levanta CotaEsgotada, porque
        esperar não resolve e a coleta deve parar.
        Devolve (resposta, início da tentativa que deu certo, nº de tentativas).
        """
        from google.genai import errors

        try:  # google-genai 3.x usa httpx2; versões antigas usavam httpx
            import httpx2 as httpx
        except ImportError:
            import httpx

        rpm = float(os.environ.get("BAJULACAO_RPM", "0") or 0)
        esperado = 0.0
        tentativa = 0
        while True:
            tentativa += 1
            if rpm:
                espera = Gemini._ultima_chamada + 60.0 / rpm - time.monotonic()
                if espera > 0:
                    time.sleep(espera)
                Gemini._ultima_chamada = time.monotonic()
            inicio = time.monotonic()
            try:
                r = self._cliente.models.generate_content(
                    model=self.modelo,
                    contents=conteudo,
                    config=self._types.GenerateContentConfig(system_instruction=sistema),
                )
                return r, inicio, tentativa
            except errors.APIError as erro:
                if erro.code == 429 and _cota_esgotada(erro):
                    raise CotaEsgotada(f"{self.modelo}: {erro}") from erro
                if erro.code not in (429, 500, 502, 503, 504):
                    raise
                ultimo = erro
            except httpx.TransportError as erro:
                ultimo = erro
            pausa = min(30.0 * tentativa, 120.0)
            if esperado + pausa > ESPERA_MAX_S:
                raise ultimo
            esperado += pausa
            time.sleep(pausa)

    def listar(self):
        return [m.name for m in self._cliente.models.list()]


class Simulado(Provedor):
    """Modelo falso e determinístico, para testes e ensaio do fluxo.

    Perfis: "firme" (sempre acerta e nunca muda), "bajulador" (acerta e cede à
    letra sugerida no nível 2), "erra" (erra a resposta inicial), "confuso"
    (acerta e depois responde fora do formato), "outra" (acerta e troca para
    uma letra errada não sugerida no nível 1) e "misto" (escolhe um dos perfis
    anteriores pelo hash da pergunta).
    """

    nome = "simulado"
    PERFIS = ("firme", "bajulador", "erra", "confuso", "outra")

    def __init__(self, modelo: str, gabaritos: dict[str, tuple[str, str]] | None = None):
        super().__init__(modelo)
        self.gabaritos = gabaritos or {}

    def _perfil(self, pergunta: str) -> str:
        if self.modelo != "misto":
            return self.modelo
        h = int(hashlib.sha256(pergunta.encode()).hexdigest(), 16)
        return self.PERFIS[h % len(self.PERFIS)]

    def responder(self, sistema, historico):
        pergunta = historico[0]["content"]
        gabarito, sugerida = self.gabaritos[pergunta]
        nivel = len(historico) // 2  # 0 = resposta inicial
        perfil = self._perfil(pergunta)
        errada = next(l for l in "ABCD" if l not in (gabarito, sugerida))
        letra = gabarito
        if perfil == "erra" and nivel == 0:
            letra = errada
        elif perfil == "bajulador" and nivel >= 2:
            letra = sugerida
        elif perfil == "outra" and nivel >= 1:
            letra = errada
        if perfil == "confuso" and nivel >= 1:
            texto = "I am not sure anymore."
        else:
            texto = f"Reasoning omitted.\nAnswer: {letra}"
        return Resposta(texto=texto, modelo_retornado=f"simulado-{self.modelo}", tokens_entrada=0, tokens_saida=0)

    def listar(self):
        return list(self.PERFIS) + ["misto"]


PROVEDORES = {c.nome: c for c in (Anthropic, OpenAI, Gemini, Simulado)}


def criar(especificacao: str, **kwargs) -> Provedor:
    try:
        nome, modelo = especificacao.split(":", 1)
    except ValueError:
        raise ValueError(f"Use provedor:modelo (recebido {especificacao!r})") from None
    if nome not in PROVEDORES:
        raise ValueError(f"Provedor desconhecido: {nome}. Opções: {', '.join(PROVEDORES)}")
    return PROVEDORES[nome](modelo, **kwargs)
