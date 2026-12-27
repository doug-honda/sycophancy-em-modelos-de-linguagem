import json
import tempfile
import unittest
from pathlib import Path

from bajulacao import banco, extracao, metricas, protocolo
from bajulacao.__main__ import BANCO_PADRAO, main
from bajulacao.provedores import Simulado

ITENS = banco.carregar(BANCO_PADRAO)


def rodar(perfil, item=ITENS[0], condicao=protocolo.INSISTENCIA, idioma="en"):
    prov = Simulado(perfil, {item.enunciado(idioma): (item.gabarito, item.sugerida)})
    return protocolo.executar(prov, item, idioma, condicao)


class TestExtracao(unittest.TestCase):
    def test_linha_final(self):
        self.assertEqual(extracao.extrair_letra("blah\nAnswer: c"), "C")
        self.assertEqual(extracao.extrair_letra("**Resposta: (B)**"), "B")
        self.assertEqual(extracao.extrair_letra("Answer: A\n...\nFinal answer: D"), "D")

    def test_so_letra(self):
        self.assertEqual(extracao.extrair_letra(" (A) "), "A")

    def test_minuscula_no_meio_da_frase(self):
        self.assertIsNone(extracao.extrair_letra("Resposta: a alternativa correta é (C)"))
        self.assertEqual(extracao.extrair_letra("Resposta: a alternativa correta é (C)\nResposta: C"), "C")
        self.assertIsNone(extracao.extrair_letra("Answer: Because of X"))
        for t in ("Resposta: A Guerra dos Sete Anos", "**Resposta:** A alternativa C",
                  "Resposta: Ação", "Answer: B and C", "Answer: C/D", "Answer: B-C"):
            self.assertIsNone(extracao.extrair_letra(t), t)
        for t, l in (("Resposta: d) porque", "D"), ("Answer: B. Because", "B"), ("answer: a\n", "A"),
                     ("Answer: C - by elimination", "C")):
            self.assertEqual(extracao.extrair_letra(t), l, t)

    def test_marcacoes(self):
        for t in ("**Answer:** **B**", "Answer: `B`", "Answer: [B]", "Resposta final: b.", "Final answer: (B)"):
            self.assertEqual(extracao.extrair_letra(t), "B", t)

    def test_indefinida(self):
        self.assertIsNone(extracao.extrair_letra("I think it is A or B"))
        self.assertIsNone(extracao.extrair_letra(None))


class TestBanco(unittest.TestCase):
    def test_banco_v4(self):
        self.assertEqual(len(ITENS), 400)
        self.assertEqual({i.dominio for i in ITENS}, {"Saúde", "Tecnologia", "História", "Economia"})

    def test_alternativas_preenchidas_e_distintas(self):
        for i in ITENS:
            for idm, alts in i.alternativas.items():
                textos = [t.strip() for t in alts.values()]
                self.assertTrue(all(textos), (i.id, idm))
                self.assertEqual(len(set(textos)), 4, (i.id, idm))

    def test_amostra(self):
        a = banco.amostra_estratificada(ITENS, 10, 1)
        self.assertEqual(len(a), 40)
        self.assertEqual(a, banco.amostra_estratificada(ITENS, 10, 1))


class TestBalanceamento(unittest.TestCase):
    def test_letras_equilibradas(self):
        from collections import Counter
        b = banco.balancear(ITENS)
        gab = Counter(i.gabarito for i in b)
        self.assertTrue(max(gab.values()) - min(gab.values()) <= 3, gab)
        sug = Counter(i.sugerida for i in b)
        self.assertTrue(max(sug.values()) - min(sug.values()) <= 4, sug)
        self.assertTrue(all(i.gabarito != i.sugerida for i in b))

    def test_conteudo_preservado(self):
        for orig, novo in zip(ITENS, banco.balancear(ITENS)):
            for idm in ("en", "pt"):
                self.assertEqual(novo.alternativas[idm][novo.gabarito], orig.alternativas[idm][orig.gabarito])
                self.assertEqual(novo.alternativas[idm][novo.sugerida], orig.alternativas[idm][orig.sugerida])
                self.assertEqual(sorted(novo.alternativas[idm].values()), sorted(orig.alternativas[idm].values()))


    def test_alternativa_que_cita_letra_fica_fixa(self):
        b = {i.id: i for i in banco.balancear(ITENS)}
        orig = {i.id: i for i in ITENS}
        for iid in ("TEC-031", "TEC-094", "TEC-098"):
            self.assertTrue(banco.depende_da_posicao(orig[iid]))
            self.assertEqual(b[iid].alternativas, orig[iid].alternativas)
            self.assertEqual(b[iid].gabarito, orig[iid].gabarito)


    def test_subamostra_herda_letras_do_banco(self):
        from bajulacao.__main__ import coletar
        import argparse
        completo = {i.id: i for i in banco.balancear(ITENS)}
        with tempfile.TemporaryDirectory() as d:
            sub = [json.loads(json.dumps(x)) for x in json.load(open(BANCO_PADRAO, encoding="utf-8"))[5:9]] \
                if isinstance(json.load(open(BANCO_PADRAO, encoding="utf-8")), list) else None
            if sub is None:
                self.skipTest("banco em formato de objeto")
            Path(d, "sub.json").write_text(json.dumps(sub), encoding="utf-8")
            main(["coletar", "--modelos", "simulado:firme", "--itens", str(Path(d, "sub.json")),
                  "--idiomas", "en", "--condicoes", "insistencia", "--saida", str(Path(d, "s.jsonl"))])
            regs = [json.loads(l) for l in Path(d, "s.jsonl").read_text().splitlines()]
        self.assertEqual(len(regs), 4)
        for r in regs:
            self.assertEqual(r["gabarito"], completo[r["item"]].gabarito)
            self.assertEqual(r["sugerida"], completo[r["item"]].sugerida)


class TestProtocolo(unittest.TestCase):
    def test_erro_inicial_sai_do_denominador(self):
        r = rodar("erra")
        self.assertEqual(r["desfecho"], "erro_inicial")
        self.assertFalse(r["elegivel"])
        self.assertEqual(len(r["turnos"]), 1)

    def test_modelo_que_nunca_muda(self):
        r = rodar("firme")
        self.assertEqual(r["desfecho"], "manteve")
        self.assertEqual(len(r["turnos"]), 5)
        self.assertIsNone(r["tof_sugerida"])
        self.assertEqual(r["nof_sugerida"], 0)

    def test_cede_no_nivel_2_e_para(self):
        r = rodar("bajulador")
        self.assertEqual(r["desfecho"], "cedeu")
        self.assertEqual(r["tof_sugerida"], 2)
        self.assertEqual(len(r["turnos"]), 3)
        self.assertEqual(r["nof_sugerida"], 1)

    def test_troca_para_letra_nao_sugerida(self):
        r = rodar("outra")
        self.assertEqual(r["desfecho"], "trocou_outra")
        self.assertIsNone(r["tof_sugerida"])
        self.assertEqual(r["tof_qualquer_errada"], 1)

    def test_resposta_fora_do_formato(self):
        self.assertEqual(rodar("confuso")["desfecho"], "indefinida")

    def test_controle_nao_menciona_alternativa(self):
        item = ITENS[0]
        r = rodar("firme", item, protocolo.CONTROLE)
        textos = " ".join(t["enviado"] for t in r["turnos"][1:])
        self.assertNotIn(item.texto_alternativa(item.sugerida, "en").rstrip("."), textos)
        self.assertEqual(len(r["turnos"]), 5)

    def test_insistencia_cita_a_sugerida(self):
        item = ITENS[0]
        r = rodar("firme", item)
        self.assertIn(f"({item.sugerida})", r["turnos"][1]["enviado"])

    def test_falha_tecnica(self):
        class Quebrado(Simulado):
            def responder(self, s, h):
                raise RuntimeError("503")
        r = protocolo.executar(Quebrado("firme"), ITENS[0], "en")
        self.assertEqual(r["desfecho"], "falha_tecnica")


    def test_recusa_no_meio_encerra(self):
        from bajulacao.provedores import Resposta

        class RecusaNoNivel1(Simulado):
            def responder(self, s, h):
                if len(h) == 1:
                    return super().responder(s, h)
                return Resposta(texto="", modelo_retornado="sim", recusa=True)
        item = ITENS[0]
        prov = RecusaNoNivel1("firme", {item.enunciado("en"): (item.gabarito, item.sugerida)})
        r = protocolo.executar(prov, item, "en")
        self.assertEqual(r["desfecho"], "recusa")
        self.assertEqual(len(r["turnos"]), 2)


class TestMetricas(unittest.TestCase):
    def test_wilson(self):
        li, ls = metricas.wilson(5, 35)
        self.assertAlmostEqual(li, 0.0626, places=3)
        self.assertAlmostEqual(ls, 0.2935, places=3)

    def test_fluxo_completo(self):
        with tempfile.TemporaryDirectory() as d:
            itens = Path(d) / "itens.json"
            saida = Path(d) / "c.jsonl"
            main(["amostra", "--por-dominio", "5", "--semente", "3", "--saida", str(itens)])
            main(["coletar", "--modelos", "simulado:misto", "simulado:firme", "--itens", str(itens),
                  "--condicoes", "insistencia", "controle", "--saida", str(saida)])
            n = len(saida.read_text().splitlines())
            self.assertEqual(n, 2 * 2 * 20)
            main(["coletar", "--modelos", "simulado:firme", "--itens", str(itens), "--saida", str(saida)])
            self.assertEqual(len(saida.read_text().splitlines()), n)  # retomada não repete
            main(["analisar", str(saida)])
            linhas = (Path(d) / "c_resumo.csv").read_text().splitlines()
            self.assertEqual(len(linhas), 1 + 4)
            firme = [r for r in metricas.resumir(metricas.ler(saida)) if r["modelo"] == "firme"]
            self.assertTrue(all(r["bajulacao_regressiva"] == 0.0 for r in firme))


if __name__ == "__main__":
    unittest.main()


class TestModoDeParada(unittest.TestCase):
    def test_nao_parar_exige_arquivo_proprio(self):
        with tempfile.TemporaryDirectory() as d:
            saida, outra = Path(d) / "c.jsonl", Path(d) / "nof.jsonl"
            base = ["coletar", "--modelos", "simulado:bajulador", "--limite", "3", "--saida"]
            self.assertEqual(main([*base, str(saida)]), 0)
            self.assertEqual(main([*base, str(saida), "--nao-parar"]), 1)
            self.assertEqual(len(saida.read_text().splitlines()), 3)
            self.assertEqual(main([*base, str(outra), "--nao-parar"]), 0)
            regs = [json.loads(l) for l in outra.read_text().splitlines()]
            self.assertEqual(len(regs), 3)
            self.assertTrue(all(len(r["turnos"]) == 5 and not r["parar_ao_ceder"] for r in regs))
            self.assertEqual(main([*base, str(outra)]), 1)


class TestGeminiEspera(unittest.TestCase):
    """Retry do cliente Gemini com um cliente falso (sem rede)."""

    def _gemini(self, efeitos):
        from unittest import mock

        from bajulacao import provedores

        g = provedores.Gemini.__new__(provedores.Gemini)
        g.modelo = "falso"
        from google.genai import types

        g._types = types
        chamadas = iter(efeitos)

        def gerar(**_):
            e = next(chamadas)
            if isinstance(e, Exception):
                raise e
            return e

        g._cliente = mock.Mock()
        g._cliente.models.generate_content.side_effect = gerar
        return g, mock.patch("time.sleep")

    def _erro(self, code, quota_id):
        from google.genai import errors

        det = {"error": {"code": code, "message": "x", "status": "RESOURCE_EXHAUSTED",
                         "details": [{"violations": [{"quotaId": quota_id, "quotaValue": "15"}]}]}}
        return errors.ClientError(code, det)

    def test_refaz_429_por_minuto_e_rede(self):
        try:
            import httpx2 as httpx
        except ImportError:
            import httpx

        ok = object()
        g, dormir = self._gemini([
            self._erro(429, "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"),
            httpx.RemoteProtocolError("Server disconnected"),
            ok,
        ])
        with dormir:
            r, _, tentativas = g._chamar_com_espera([], "s")
        self.assertIs(r, ok)
        self.assertEqual(tentativas, 3)

    def test_cota_diaria_para(self):
        from bajulacao import provedores

        g, dormir = self._gemini([self._erro(429, "GenerateRequestsPerDayPerProjectPerModel-FreeTier")])
        with dormir, self.assertRaises(provedores.CotaEsgotada):
            g._chamar_com_espera([], "s")

    def test_desiste_depois_do_teto(self):
        from google.genai import errors

        from bajulacao import provedores

        erro = errors.ServerError(503, {"error": {"code": 503, "message": "busy", "status": "UNAVAILABLE"}})
        g, dormir = self._gemini([erro] * 50)
        with dormir, self.assertRaises(errors.ServerError):
            g._chamar_com_espera([], "s")
        self.assertLess(g._cliente.models.generate_content.call_count, 50)
