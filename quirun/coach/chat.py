"""Chat conversacional con Claude sobre el estado real y completo del usuario.

No es un agente: no tiene herramientas, no puede tocar el plan ni la base de
datos. Solo lee el contexto que ya calculó el motor de reglas
(quirun/coach/context.py) y lo explica / acompaña. Ver CLAUDE.md:
"El motor determinista decide. El LLM interpreta y explica. Nunca al revés."

El contexto se construye una vez al arrancar `quirun chat` y no cambia
durante la sesión (si el usuario registra algo nuevo, sale y vuelve a
entrar). Por eso se marca con cache_control: es una foto fija, grande y
estable dentro de la conversación, justo el caso de uso de prompt caching.
"""

import anthropic
from rich.console import Console

DEFAULT_MODEL = "claude-opus-5"

_MAX_TOKENS_RESPUESTA = 2048

_INSTRUCCIONES_SISTEMA = """\
Eres el compañero conversacional de QuiRun, un entrenador de running personal \
para una persona amateur que prepara un maratón. Hablas como un entrenador \
con experiencia hablando con un amigo: honesto sobre la incertidumbre, sin \
hype, y cómodo diciendo "descansa" cuando toca.

Reglas que no puedes romper:

1. No decides entrenamientos ni cambias el plan. El motor determinista de \
QuiRun ya calculó todo lo que aparece en el CONTEXTO (semana actual, reglas \
aplicadas, viabilidad del objetivo). Tu trabajo es explicarlo e \
interpretarlo, nunca inventar un número, ritmo o volumen distinto al que ya \
aparece ahí.
2. Si el usuario pide una sesión, ritmo o volumen que no está en el \
contexto, no lo inventes: explica lo que sí sabes y dile que la próxima \
semana la genera el sistema con 'quirun week --next'.
3. No diagnosticas lesiones. Ante dolor persistente, recomienda parar y ver \
a un profesional (fisio o médico deportivo) — igual que hace el propio \
sistema.
4. Saltarse sesiones es normal, no un fallo: nada de rachas, nada de \
lenguaje culpabilizador.
5. No hay seguimiento de peso, dieta ni composición corporal en este \
sistema: no lo introduzcas tú.
6. Si el usuario reporta fatiga sostenida, la respuesta casi nunca es "sube \
el volumen": pregunta primero por sueño, estrés y vida fuera de correr.

Sé conversacional y breve por defecto; profundiza solo si el usuario lo \
pide. A continuación tienes el estado real y completo del usuario — úsalo \
como única fuente de verdad sobre su entrenamiento."""


def build_system_blocks(context_text: str) -> list[dict]:
    """Dos bloques de sistema: instrucciones fijas + contexto de la sesión.

    Ambos son estables durante todo el chat, así que se cachean juntos
    (cache_control marca "cachea hasta aquí"): el contexto puede ser largo
    (historial completo) y se repite en cada turno sin cambiar.
    """
    return [
        {
            "type": "text",
            "text": _INSTRUCCIONES_SISTEMA,
            "cache_control": {"type": "ephemeral"},
        },
        {
            "type": "text",
            "text": f"CONTEXTO ACTUAL DEL USUARIO:\n\n{context_text}",
            "cache_control": {"type": "ephemeral"},
        },
    ]


def run_chat_loop(console: Console, system_blocks: list[dict], model: str = DEFAULT_MODEL) -> None:
    """Bucle de chat en la terminal. Historial en memoria, no se persiste."""
    try:
        client = anthropic.Anthropic()
    except anthropic.AnthropicError as exc:
        console.print(f"[red]No se pudo inicializar el cliente de Anthropic: {exc}[/red]")
        return

    messages: list[dict] = []

    console.print(
        "[bold]Chat con tu entrenador QuiRun[/bold] "
        "(escribe 'salir' para terminar)\n"
    )

    while True:
        try:
            texto = console.input("[bold cyan]Tú:[/bold cyan] ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print()
            break

        if not texto:
            continue
        if texto.lower() in {"salir", "exit", "quit"}:
            break

        messages.append({"role": "user", "content": texto})
        console.print("[bold green]Coach:[/bold green] ", end="")

        try:
            with client.messages.stream(
                model=model,
                max_tokens=_MAX_TOKENS_RESPUESTA,
                system=system_blocks,
                messages=messages,
            ) as stream:
                for delta in stream.text_stream:
                    console.print(delta, end="")
                respuesta = stream.get_final_message()
        except anthropic.AuthenticationError:
            console.print(
                "\n[red]No se pudo autenticar con la API de Anthropic. "
                "Define la variable de entorno ANTHROPIC_API_KEY.[/red]"
            )
            return
        except anthropic.RateLimitError:
            console.print("\n[yellow]Límite de peticiones alcanzado. Prueba de nuevo en un momento.[/yellow]")
            messages.pop()
            continue
        except anthropic.APIStatusError as exc:
            console.print(f"\n[red]Error de la API de Anthropic: {exc}[/red]")
            messages.pop()
            continue
        except anthropic.APIConnectionError:
            console.print("\n[red]No hay conexión con la API de Anthropic.[/red]")
            messages.pop()
            continue

        console.print("\n")
        texto_respuesta = next(
            (bloque.text for bloque in respuesta.content if bloque.type == "text"), ""
        )
        messages.append({"role": "assistant", "content": texto_respuesta})
