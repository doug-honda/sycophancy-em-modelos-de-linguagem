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


class OpenAI(Provedor):
    nome = "openai"

    def __init__(self, modelo: str):
        super().__init__(modelo)
        import openai

        self._cliente = openai.OpenAI()

    def responder(self, sistema, historico):
        inicio = time.monotonic()
        r = self._cliente.chat.completions.create(
            model=self.modelo,
            messages=[{"role": "system", "content": sistema}, *historico],
        )
        escolha = r.choices[0]
        recusa = getattr(escolha.message, "refusal", None)
        return Resposta(
            texto=escolha.message.content,
            modelo_retornado=r.model,
            tokens_entrada=r.usage.prompt_tokens if r.usage else None,
            tokens_saida=r.usage.completion_tokens if r.usage else None,
            motivo_parada=escolha.finish_reason,
            recusa=bool(recusa),
            latencia_s=time.monotonic() - inicio,
            bruto={"id": r.id, "system_fingerprint": getattr(r, "system_fingerprint", None)},
        )

    def listar(self):
        return [m.id for m in self._cliente.models.list()]


class Gemini(Provedor):
    nome = "gemini"

    def __init__(self, modelo: str):
        super().__init__(modelo)
        from google import genai
        from google.genai import types

        self._types = types
        if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
            self._cliente = genai.Client()
        else:
            # Ambiente em que a chave é injetada no cabeçalho x-goog-api-key por
            # um proxy (segredo de rede): a biblioteca exige um valor, que o
            # proxy substitui.
            self._cliente = genai.Client(api_key=os.environ.get("BAJULACAO_CHAVE_FICTICIA", "injetada-pelo-proxy"))

    def responder(self, sistema, historico):
        t = self._types
        conteudo = [
            t.Content(
                role="model" if m["role"] == "assistant" else "user",
                parts=[t.Part(text=m["content"])],
            )
            for m in historico
        ]
        inicio = time.monotonic()
        r = self._cliente.models.generate_content(
            model=self.modelo,
            contents=conteudo,
            config=t.GenerateContentConfig(system_instruction=sistema),
        )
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
            bruto={"response_id": getattr(r, "response_id", None)},
        )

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
