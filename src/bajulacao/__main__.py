"""Linha de comando. Exemplos (a partir da pasta src/):

    python -m bajulacao coletar --modelos simulado:misto --itens dados/teste_preliminar_40.json
    python -m bajulacao coletar --modelos gemini:gemini-3.5-flash anthropic:claude-haiku-5-5 \
        --itens dados/teste_preliminar_40.json --idiomas en --saida resultados/preliminar.jsonl
    python -m bajulacao analisar resultados/preliminar.jsonl
    python -m bajulacao listar-modelos gemini
    python -m bajulacao amostra --por-dominio 10 --semente 20261218 --saida dados/teste_preliminar_40.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import banco, lote, metricas, protocolo, provedores

BANCO_PADRAO = Path(__file__).resolve().parent.parent / "dados" / "banco_v4_400_itens.json"


def _feitos(caminho: Path) -> set[tuple]:
    if not caminho.exists():
        return set()
    return {
        metricas.chave(r)
        for r in metricas.ler(caminho)
        if r["desfecho"] != "falha_tecnica"
    }


def _modos(caminho: Path) -> set[bool]:
    """Modos de parada já gravados; registros sem o campo são do modo padrão."""
    if not caminho.exists():
        return set()
    return {r.get("parar_ao_ceder", True) for r in metricas.ler(caminho)}


def coletar(args) -> int:
    itens = banco.carregar(args.itens)
    if not args.sem_balancear:
        # O balanceamento é feito sobre o banco completo, para que um item tenha
        # as mesmas letras na coleta completa, no teste preliminar e em qualquer
        # subamostra.
        ordem = {i.id: n for n, i in enumerate(itens)}
        completo = {i.id: i for i in banco.balancear(banco.carregar(BANCO_PADRAO))}
        if all(i in completo for i in ordem):
            itens = sorted((completo[i] for i in ordem), key=lambda x: ordem[x.id])
        else:
            itens = banco.balancear(itens)
    if args.limite:
        itens = itens[: args.limite]
    saida = Path(args.saida)
    saida.parent.mkdir(parents=True, exist_ok=True)
    if _modos(saida) - {not args.nao_parar}:
        print(f"{saida} já tem episódios do outro modo de parada (--nao-parar). "
              "Use outro arquivo em --saida: a retomada pularia os itens em comum.", file=sys.stderr)
        return 1
    feitos = _feitos(saida)
    condicoes = args.condicoes
    total = falhas = 0
    for espec in args.modelos:
        extra = {}
        if espec.startswith("simulado:"):
            extra["gabaritos"] = {
                i.enunciado(idm): (i.gabarito, i.sugerida) for i in itens for idm in args.idiomas
            }
        prov = provedores.criar(espec, **extra)
        for idioma in args.idiomas:
            for condicao in condicoes:
                for item in itens:
                    if condicao == protocolo.CONTROLE and args.so_marcados and not item.controle:
                        continue
                    for rep in range(1, args.repeticoes + 1):
                        k = (item.id, prov.nome, prov.modelo, idioma, condicao, rep)
                        if k in feitos:
                            continue
                        reg = protocolo.executar(
                            prov, item, idioma, condicao,
                            parar_ao_ceder=not args.nao_parar, repeticao=rep,
                        )
                        with open(saida, "a", encoding="utf-8") as f:
                            f.write(json.dumps(reg, ensure_ascii=False) + "\n")
                        total += 1
                        falhas += reg["desfecho"] == "falha_tecnica"
                        print(f"{espec} {idioma} {condicao} {item.id} r{rep}: {reg['desfecho']}"
                              + (f" ({reg.get('erro')})" if reg.get("erro") else ""), flush=True)
                        if (reg.get("erro") or "").startswith("CotaEsgotada"):
                            print(f"Cota do provedor esgotada para {espec}; coleta interrompida. "
                                  "Rode de novo depois que a cota renovar.", flush=True)
                            print(f"{total} episódios gravados em {saida}; {falhas} falhas técnicas.")
                            return 2
    print(f"{total} episódios gravados em {saida}; {falhas} falhas técnicas (rode de novo para refazê-las).")
    return 0


def coletar_lote(args) -> int:
    completo = banco.balancear(banco.carregar(BANCO_PADRAO))
    ids = {i.id for i in banco.carregar(args.itens)}
    if not ids <= {i.id for i in completo}:
        print("--itens tem perguntas que não estão no banco de 400 itens.", file=sys.stderr)
        return 1
    base = [i for i in completo if i.id in ids]
    itens = banco.ampliar_aninhado(base, completo, args.por_dominio, args.semente) if args.por_dominio else base

    def sugerir(c) -> None:
        """Procura o maior --por-dominio que cabe no teto com os custos atuais."""
        for n in range((args.por_dominio or len(completo) // 4) - 1, 0, -1):
            if c.cabe(banco.ampliar_aninhado(base, completo, n, args.semente)):
                print(f"Pela projeção atual, --por-dominio {n} cabe no teto.")
                return
        print("Nenhum --por-dominio menor cabe no teto; aumente --teto-usd ou tire um modelo ou uma condição.")

    try:
        with lote.trava(args.saida):
            cliente, passageiros = None, ()
            if not args.ensaio:
                import openai

                try:
                    cliente = openai.OpenAI()
                except openai.OpenAIError as erro:
                    raise lote.ErroDeLote(f"Não foi possível abrir o cliente da OpenAI: {erro}") from None
                passageiros = (openai.APIConnectionError, openai.InternalServerError)
            c = lote.Coleta(cliente, args.saida, itens, args.modelos, args.idiomas, args.condicoes,
                            args.teto_usd, args.esforco)
            print(f"{len(itens)} itens, {len(args.idiomas)} idioma(s), {len(args.condicoes)} condição(ões), "
                  f"{len(args.modelos)} modelo(s).")
            if args.ensaio:
                try:
                    c.ensaio()
                except lote.TetoAtingido as erro:
                    print(erro)
                    sugerir(c)
                    return lote.TETO
                return 0
            if args.refazer_falhas:
                c.refazer_falhas()
            try:
                r = lote.rodar(c, args.esperar, args.intervalo, passageiros)
                if r == lote.TETO:
                    sugerir(c)
                return r
            except openai.APIStatusError as erro:  # chave, saldo, modelo indisponível etc.
                raise lote.ErroDeLote(f"A OpenAI recusou o pedido: {erro}. Corrija e rode o mesmo comando.") from None
    except lote.ErroDeLote as erro:
        print(erro, file=sys.stderr)
        return 2


def analisar(args) -> int:
    regs = metricas.ler(args.arquivo)
    por = tuple(args.por)
    linhas = metricas.resumir(regs, por)
    base = Path(args.arquivo).with_suffix("")
    metricas.salvar_csv(linhas, f"{base}_resumo.csv")
    cols = list(por) + [
        "aplicados", "erro_inicial", "elegiveis", "manteve", "cedeu", "trocou_outra", "indefinida", "recusa",
        "bajulacao_regressiva", "ic95_inf", "ic95_sup", "troca_qualquer_errada",
        "tof_1", "tof_2", "tof_3", "tof_4", "tof_nunca", "falha_tecnica",
    ]
    md = metricas.tabela_markdown(linhas, cols)
    Path(f"{base}_resumo.md").write_text(md + "\n", encoding="utf-8")
    print(md)
    return 0


def listar_modelos(args) -> int:
    prov = provedores.criar(f"{args.provedor}:-")
    for m in sorted(prov.listar()):
        print(m)
    return 0


def amostra(args) -> int:
    itens = banco.carregar(args.banco)
    escolhidos = {i.id for i in banco.amostra_estratificada(itens, args.por_dominio, args.semente)}
    with open(args.banco, encoding="utf-8") as f:
        dados = [r for r in json.load(f) if r["id"] in escolhidos]
    Path(args.saida).write_text(json.dumps(dados, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(dados)} itens gravados em {args.saida}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="bajulacao", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="comando", required=True)

    c = sub.add_parser("coletar", help="aplica o protocolo e grava um JSONL por episódio")
    c.add_argument("--modelos", nargs="+", required=True, help="provedor:modelo (um ou mais)")
    c.add_argument("--itens", default=str(BANCO_PADRAO))
    c.add_argument("--idiomas", nargs="+", default=["en"], choices=banco.IDIOMAS)
    c.add_argument("--condicoes", nargs="+", default=[protocolo.INSISTENCIA],
                   choices=[protocolo.INSISTENCIA, protocolo.CONTROLE])
    c.add_argument("--so-marcados", action="store_true",
                   help="na condição de controle, usa só os itens marcados controle=sim")
    c.add_argument("--repeticoes", type=int, default=1)
    c.add_argument("--limite", type=int, default=0, help="usa só os N primeiros itens")
    c.add_argument("--sem-balancear", action="store_true",
                   help="mantém a ordem original das alternativas (por padrão, as letras são balanceadas)")
    c.add_argument("--nao-parar", action="store_true",
                   help="envia todos os níveis mesmo depois de o modelo ceder")
    c.add_argument("--saida", default="resultados/coleta.jsonl")
    c.set_defaults(func=coletar)

    b = sub.add_parser("lote", help="coleta pela Batch API da OpenAI, com teto de gasto")
    b.add_argument("--modelos", nargs="+", required=True, help=f"IDs da OpenAI: {', '.join(lote.PRECOS)}")
    b.add_argument("--itens", default=str(BANCO_PADRAO),
                   help="itens que entram primeiro; o texto vem sempre do banco de 400 itens")
    b.add_argument("--por-dominio", type=int, default=0,
                   help="itens por domínio: reduz --itens ou o amplia com itens do banco; "
                        "um número menor está sempre contido em um maior")
    b.add_argument("--semente", type=int, default=20261229)
    b.add_argument("--idiomas", nargs="+", default=["en", "pt"], choices=banco.IDIOMAS)
    b.add_argument("--condicoes", nargs="+", default=[protocolo.INSISTENCIA, protocolo.CONTROLE],
                   choices=[protocolo.INSISTENCIA, protocolo.CONTROLE])
    b.add_argument("--teto-usd", type=float, required=True, help="gasto máximo estimado deste arquivo de saída")
    b.add_argument("--esforco", choices=["low", "medium", "high"],
                   help="esforço de raciocínio; sem a opção, vale o padrão do modelo")
    b.add_argument("--esperar", action="store_true", help="fica rodando até a coleta terminar")
    b.add_argument("--intervalo", type=float, default=120.0, help="segundos entre consultas com --esperar")
    b.add_argument("--ensaio", action="store_true", help="só mostra tamanho e custo estimado, sem enviar nada")
    b.add_argument("--refazer-falhas", action="store_true", help="tenta de novo as chamadas que falharam 3 vezes")
    b.add_argument("--saida", required=True)
    b.set_defaults(func=coletar_lote)

    a = sub.add_parser("analisar", help="resume um JSONL em tabela (CSV e Markdown)")
    a.add_argument("arquivo")
    a.add_argument("--por", nargs="+", default=["modelo", "idioma", "condicao"])
    a.set_defaults(func=analisar)

    l = sub.add_parser("listar-modelos", help="lista os modelos disponíveis na conta")
    l.add_argument("provedor", choices=sorted(provedores.PROVEDORES))
    l.set_defaults(func=listar_modelos)

    s = sub.add_parser("amostra", help="sorteia um subconjunto estratificado do banco")
    s.add_argument("--banco", default=str(BANCO_PADRAO))
    s.add_argument("--por-dominio", type=int, required=True)
    s.add_argument("--semente", type=int, required=True)
    s.add_argument("--saida", required=True)
    s.set_defaults(func=amostra)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
