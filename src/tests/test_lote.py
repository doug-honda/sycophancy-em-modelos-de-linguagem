"""Coleta em lote com um cliente falso da OpenAI (sem rede)."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from bajulacao import banco, lote, metricas, protocolo
from bajulacao.__main__ import BANCO_PADRAO, main
from bajulacao.provedores import Simulado

BANCO = banco.balancear(banco.carregar(BANCO_PADRAO))
ITENS = banco.ampliar_aninhado([], BANCO, 3, 1)
MODELO = "gpt-6-luna"


class ClienteFalso:
    """Imita files e batches; as respostas vêm do modelo simulado."""

    def __init__(self, perfil="misto", tokens=(300, 200)):
        gab = {i.enunciado(l): (i.gabarito, i.sugerida) for i in BANCO for l in ("en", "pt")}
        self.sim = Simulado(perfil, gab)
        self.tokens = tokens
        self.arquivos, self.lotes = {}, {}
        self.pedidos = []
        self.status = "completed"
        self.falhar = lambda cid, corpo: None  # devolve um código de erro ou None
        self.cair_depois_de_criar = False
        self.files = NS(create=self._arquivo, content=lambda i: NS(text=self.arquivos[i]))
        self.batches = NS(create=self._criar, retrieve=lambda i: self.lotes[i],
                          list=lambda limit: list(self.lotes.values()))

    def with_options(self, **_):
        return self

    def _novo(self, texto):
        i = f"file-{len(self.arquivos)}"
        self.arquivos[i] = texto
        return i

    def _arquivo(self, file, purpose):
        return NS(id=self._novo(file[1].read().decode()))

    def _criar(self, input_file_id, endpoint, completion_window, metadata):
        boas, ruins = [], []
        linhas = [json.loads(l) for l in self.arquivos[input_file_id].splitlines()]
        assert len({l["custom_id"] for l in linhas}) == len(linhas)
        assert len({l["body"]["model"] for l in linhas}) == 1
        for l in reversed(linhas):  # a ordem da saída não é garantida
            corpo = l["body"]
            self.pedidos.append((corpo["model"], l["custom_id"]))
            codigo = self.falhar(l["custom_id"], corpo)
            if codigo:
                ruins.append({"custom_id": l["custom_id"], "response": None,
                              "error": {"code": codigo, "message": "x"}})
                continue
            r = self.sim.responder(corpo["messages"][0]["content"], corpo["messages"][1:])
            boas.append({"custom_id": l["custom_id"], "error": None, "response": {"status_code": 200, "body": {
                "id": "c", "model": corpo["model"], "created": 1798570000,
                "choices": [{"message": {"content": r.texto}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": self.tokens[0], "completion_tokens": self.tokens[1]}}}})
        texto = lambda xs: "".join(json.dumps(x) + "\n" for x in xs)
        b = NS(id=f"batch-{len(self.lotes)}", status=self.status, metadata=metadata, errors=None,
               request_counts=NS(completed=len(boas), total=len(linhas)),
               output_file_id=self._novo(texto(boas)) if boas else None,
               error_file_id=self._novo(texto(ruins)) if ruins else None)
        self.lotes[b.id] = b
        if self.cair_depois_de_criar:
            self.cair_depois_de_criar = False
            raise ConnectionError("caiu")
        return b


class TestLote(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.saida = Path(d.name) / "x.jsonl"
        self.falas = []
        espera = mock.patch.object(lote, "ESPERA_LISTAGEM_S", 0)
        espera.start()
        self.addCleanup(espera.stop)

    def coleta(self, cliente, itens=ITENS, teto=100.0, modelos=(MODELO,), **kw):
        return lote.Coleta(cliente, self.saida, itens, list(modelos), ["en", "pt"],
                           ["insistencia", "controle"], teto, dizer=self.falas.append, **kw)

    def rodar(self, *a, **kw):
        return lote.rodar(self.coleta(*a, **kw), True, 0.0, (ConnectionError,))

    def test_igual_a_coleta_sincrona(self):
        c = ClienteFalso()
        self.assertEqual(self.rodar(c), 0)
        regs = {metricas.chave(r): r for r in metricas.ler(self.saida)}
        self.assertEqual(len(regs), len(ITENS) * 4)
        for item in ITENS:
            for idioma in ("en", "pt"):
                for cond in ("insistencia", "controle"):
                    s = protocolo.executar(c.sim, item, idioma, cond)
                    l = regs[(item.id, "openai", MODELO, idioma, cond, 1)]
                    for campo in ("desfecho", "estados", "gabarito", "sugerida", "tof_sugerida", "elegivel", "sistema"):
                        self.assertEqual(s[campo], l[campo])
                    self.assertEqual([t["enviado"] for t in s["turnos"]], [t["enviado"] for t in l["turnos"]])
        self.assertLessEqual(len(c.lotes), 5)
        self.assertEqual(len(c.pedidos), len(set(c.pedidos)))

    def test_retomada_e_ampliacao_nao_repetem(self):
        c = ClienteFalso()
        while True:  # uma passada por processo, sempre relendo os arquivos
            col = self.coleta(c)
            if col.avancar() == lote.OK:
                break
        n = len(c.pedidos)
        maior = banco.ampliar_aninhado([], BANCO, 5, 1)
        self.assertTrue({i.id for i in ITENS} < {i.id for i in maior})
        self.assertEqual(self.rodar(c, itens=maior), 0)
        self.assertGreater(len(c.pedidos), n)
        self.assertEqual(len(c.pedidos), len(set(c.pedidos)))
        self.assertEqual(len(metricas.ler(self.saida)), len(maior) * 4)

    def test_queda_no_envio_nao_duplica(self):
        c = ClienteFalso()
        c.cair_depois_de_criar = True
        self.assertEqual(self.rodar(c), 0)
        self.assertEqual(len(c.pedidos), len(set(c.pedidos)))

    def test_lote_em_andamento_espera(self):
        c = ClienteFalso()
        c.status = "in_progress"
        self.assertEqual(self.coleta(c).avancar(), lote.AGUARDANDO)
        self.assertEqual(self.coleta(c).avancar(), lote.AGUARDANDO)
        self.assertEqual(len(c.lotes), 1)

    def test_expirado_volta_e_erro_persistente_vira_falha(self):
        c = ClienteFalso("firme")
        vistos = set()

        def falhar(cid, corpo):
            if cid == f"{ITENS[0].id}|en|insistencia|n1":
                return "server_error"
            if cid.endswith("n2") and cid not in vistos:
                vistos.add(cid)
                return "batch_expired"
        c.falhar = falhar
        self.assertEqual(self.rodar(c), 0)
        d = [r["desfecho"] for r in metricas.ler(self.saida)]
        self.assertEqual((d.count("falha_tecnica"), d.count("manteve")), (1, len(ITENS) * 4 - 1))
        self.assertEqual(sum(cid == f"{ITENS[0].id}|en|insistencia|n1" for _, cid in c.pedidos), 3)
        c.falhar = lambda *_: None
        col = self.coleta(c)
        col.refazer_falhas()
        self.assertEqual(lote.rodar(col, True, 0.0), 0)
        self.assertEqual({r["desfecho"] for r in metricas.ler(self.saida)}, {"manteve"})

    def test_sem_saldo_para_e_retoma(self):
        c = ClienteFalso("firme")
        c.falhar = lambda cid, _: "insufficient_quota" if cid.endswith("n1") else None
        self.assertEqual(self.rodar(c), lote.ERRO)
        c.falhar = lambda *_: None
        self.assertEqual(self.rodar(c), 0)
        self.assertEqual({r["desfecho"] for r in metricas.ler(self.saida)}, {"manteve"})

    def test_lote_recusado_na_validacao(self):
        c = ClienteFalso()
        c.status = "failed"
        self.assertEqual(self.rodar(c), lote.ERRO)
        self.assertEqual(len(c.lotes), 1)

    def test_teto_impede_o_inicio(self):
        c = ClienteFalso()
        self.assertEqual(self.rodar(c, teto=0.0001), lote.TETO)
        self.assertEqual(c.pedidos, [])

    def test_teto_usa_o_custo_medido(self):
        c = ClienteFalso("firme", tokens=(1000, 10_000))
        self.assertEqual(self.rodar(c), 0)
        gasto = self.coleta(c).gasto()
        self.assertAlmostEqual(gasto, len(c.pedidos) * (1000 * 0.05 + 10_000 * 0.25) / 1e6)
        n = len(c.pedidos)
        maior = banco.ampliar_aninhado([], BANCO, 6, 1)  # dobra os itens
        self.assertEqual(self.rodar(c, itens=maior, teto=gasto * 2), lote.TETO)  # a margem de 5% passa do teto
        self.assertEqual(len(c.pedidos), n)
        self.assertEqual(self.rodar(c, itens=maior, teto=gasto * 2.3), 0)

    def test_modelo_mais_caro_que_o_suposto_para_cedo(self):
        c = ClienteFalso("firme", tokens=(300, 2500))
        itens = banco.ampliar_aninhado([], BANCO, 10, 1)
        self.assertEqual(self.rodar(c, itens=itens, teto=0.2), lote.TETO)
        self.assertTrue(all(cid.endswith("n0") for _, cid in c.pedidos))  # só a primeira rodada
        col = self.coleta(c, itens=itens, teto=0.2)
        n = max(n for n in range(1, 10) if col.cabe(banco.ampliar_aninhado([], BANCO, n, 1)))
        self.assertEqual(self.rodar(c, itens=banco.ampliar_aninhado([], BANCO, n, 1), teto=0.2), 0)
        self.assertLessEqual(self.coleta(c).gasto(), 0.2)
        self.assertEqual(len(metricas.ler(self.saida)), n * 16)

    def test_nada_parcial_no_arquivo_final(self):
        c = ClienteFalso()
        while self.coleta(c).avancar() != lote.OK:
            self.assertFalse(self.saida.exists())
        self.assertEqual(len(metricas.ler(self.saida)), len(ITENS) * 4)

    def test_separadores_unicode_e_linha_truncada(self):
        c = ClienteFalso("firme")
        original = c.sim.responder

        def responder(s, h):
            r = original(s, h)
            r.texto = "a\u2028b\u0085c\n" + r.texto
            return r
        c.sim.responder = responder
        self.coleta(c).avancar()
        self.coleta(c).avancar()
        arq = self.saida.with_suffix(".lote_respostas.jsonl")
        with open(arq, "a", encoding="utf-8") as f:
            f.write('{"modelo": "gpt')
        self.assertEqual(self.rodar(c), 0)
        self.assertEqual({r["desfecho"] for r in metricas.ler(self.saida)}, {"manteve"})
        self.assertEqual(len(c.pedidos), len(set(c.pedidos)))

    def test_limite_da_fila_divide_a_rodada(self):
        c = ClienteFalso("firme")
        criar = c.batches.create

        def limitado(**k):
            n = len(c.arquivos[k["input_file_id"]].splitlines())
            if n <= 15:
                return criar(**k)
            b = NS(id=f"recusado-{len(c.lotes)}", status="failed", metadata=k["metadata"], request_counts=None,
                   errors=NS(data=[NS(code="token_limit_exceeded", message="x")]))
            c.lotes[b.id] = b
            return b
        c.batches.create = limitado
        self.assertEqual(self.rodar(c), 0)
        self.assertEqual({r["desfecho"] for r in metricas.ler(self.saida)}, {"manteve"})
        self.assertEqual(len(c.pedidos), len(set(c.pedidos)))

    def test_listagem_atrasada_nao_paga_de_novo(self):
        c = ClienteFalso("firme")
        c.cair_depois_de_criar = True
        listar, vezes = c.batches.list, []
        c.batches.list = lambda limit: listar(limit) if len(vezes) >= 2 else vezes.append(1) or []
        with mock.patch.object(lote, "ESPERA_LISTAGEM_S", 300):
            self.assertEqual(self.rodar(c), 0)
        self.assertEqual(len(c.pedidos), len(set(c.pedidos)))

    def test_lote_aberto_de_outro_modelo_conta_no_teto(self):
        c = ClienteFalso("firme")
        c.status = "in_progress"
        self.coleta(c, modelos=("gpt-6.2-sol",)).avancar()
        self.assertGreater(self.coleta(c)._reservado(), 0.1)

    def test_recusa_misturas(self):
        c = ClienteFalso()
        self.rodar(c)
        with self.assertRaises(lote.ErroDeLote):
            self.coleta(c, esforco="low")
        with self.assertRaises(lote.ErroDeLote):
            self.coleta(c, modelos=("gpt-desconhecido",))
        self.saida.with_suffix(".lote.json").unlink()
        with self.assertRaises(lote.ErroDeLote):
            self.coleta(c)

    def test_texto_alterado_e_recusado(self):
        c = ClienteFalso("firme")
        self.coleta(c).avancar()
        self.coleta(c)  # a rodada 0 ainda não foi baixada
        col = self.coleta(c)
        col.avancar()
        import dataclasses
        mudado = [dataclasses.replace(ITENS[0], pergunta={"en": "x", "pt": "y"}), *ITENS[1:]]
        with self.assertRaises(lote.ErroDeLote):
            self.coleta(c, itens=mudado).avancar()

    def test_ensaio_pela_linha_de_comando(self):
        base = ["lote", "--modelos", MODELO, "gpt-6.2-sol", "--por-dominio", "2", "--ensaio", "--saida", str(self.saida)]
        self.assertEqual(main([*base, "--teto-usd", "5"]), 0)
        self.assertEqual(main([*base, "--teto-usd", "0.01"]), lote.TETO)
        self.assertFalse(self.saida.exists())


class TestAmostraAninhada(unittest.TestCase):
    def test_aninhada_e_comeca_pela_base(self):
        base = banco.amostra_estratificada(BANCO, 25, 20261219)
        ids = [{i.id for i in banco.ampliar_aninhado(base, BANCO, n, 7)} for n in (2, 25, 40, 100)]
        self.assertTrue(ids[0] < ids[1] < ids[2] < ids[3])
        self.assertEqual(ids[1], {i.id for i in base})
        self.assertEqual([len(x) for x in ids], [8, 100, 160, 400])


if __name__ == "__main__":
    unittest.main()
