"""Terminal adapter for profile-bound tools, read-only analysis and career chat."""
import json

from backend.ai.exceptions import LLMError
from backend.ai.llm_service import LLMService
from backend.ai.message_parser import MessageParser
from backend.ai.orchestrator import Orchestrator
from backend.ai.config import Settings
from backend.ai.memory.conversation import Conversation
from backend.ai.memory.state import safe
from backend.errors import ServiceError
from time import monotonic
from backend.services import Tracker
from .ui import UI


def run_chat(ui: UI, tracker: Tracker | None = None) -> None:
    ui.heading("ApplyMind AI Assistant")
    ui.say("Manage this profile's applications or ask career questions. /analyze previews an interpretation; /help lists commands." if tracker else "Career Q&A and read-only analysis.")
    try:
        service = LLMService.local()
    except LLMError as exc:
        ui.say(str(exc), "red")
        if not tracker:
            return
        service = None
    model = service.settings.ollama_model if service else "unconfigured"
    parser = MessageParser(service.provider if service else None)
    try:
        settings = service.settings if service else Settings.load(memory_only=True)
    except LLMError as exc:
        ui.say(str(exc), "red")
        return
    memory = Conversation(tracker, service, settings=settings) if tracker and settings.memory_enabled else None
    chat = memory or (Orchestrator(tracker, service, timeout=settings.pending_action_timeout) if tracker else None)
    if memory:
        ui.say(f"Conversation #{memory.sessions.id}. Use /sessions and /resume to return to earlier chats.")
    analyzing = debug = False

    def status():
        if service is None:
            raise LLMError("Check the AI settings in .env and reopen chat. Rule-based tracker commands are available.")
        version = service.provider.check_connection()
        installed = model in service.provider.list_models()
        ui.say(f"Connected to Ollama {version} · {model} · {'installed' if installed else 'missing; check ollama list'}")

    try:
        status()
    except LLMError as exc:
        ui.say(f"Model {model} · status unavailable: {exc}", "yellow")
    while True:
        try:
            prompt = ui.ask("Analyze" if analyzing else "You")
            command = prompt.lower()
            verb, _, argument = prompt.partition(" ")
            verb = verb.lower()
            if command == "/exit":
                return
            if command == "/help":
                ui.say("/applications lists records · /dashboard shows metrics · /cancel discards a pending action · /analyze toggles read-only analysis · /debug toggles details · /clear resets the session · /exit returns · /model · /status")
                if memory:
                    ui.say("/new · /history · /sessions · /resume [ID] · /rename [title] · /memory · /delete-session [ID] · /correct company|role|location VALUE during a pending action")
                if tracker:
                    ui.say("/semantic [question] · /index · /reindex · /index-stats · /embedding [text] · /similarity")
            elif tracker and not analyzing and verb in ("/index", "/reindex", "/index-stats", "/embedding", "/similarity"):
                from .semantic import retrieval_command
                retrieval_command(ui, tracker, verb, argument)
            elif chat and not analyzing and verb == "/semantic":
                chat.cancel()
                query = argument.strip() or ui.ask("Search question", required=True)
                result = chat.handle("/semantic " + query)
                ui.say(result.message)
                if result.data:
                    ui.table("Semantic results", ("ID", "Company", "Role", "Cosine", "Source", "Evidence"),
                        ((h["application_id"], h["company_name"], h["job_role"], f'{h["score"]:.4f}', h["source"], h["excerpt"]) for h in result.data))
                if debug:
                    ui.say(json.dumps(chat.debug, ensure_ascii=False, default=str))
            elif memory and verb in ("/new", "/history", "/sessions", "/resume", "/rename", "/memory", "/delete-session"):
                sessions = memory.sessions
                if verb == "/history":
                    ui.table("Conversation history", ("Speaker", "Message"), sessions.history())
                elif verb == "/sessions":
                    ui.table("Conversations", ("ID", "Title", "Last activity"), sessions.listing())
                elif verb == "/memory":
                    ui.details("Conversation memory", memory.describe())
                elif verb == "/rename":
                    sessions.rename(argument or ui.ask("New conversation title", required=True))
                    ui.say("Conversation renamed.")
                elif verb == "/new":
                    memory.open()
                    ui.say(f"Started conversation #{sessions.id}.")
                else:
                    if not argument:
                        ui.table("Conversations", ("ID", "Title", "Last activity"), sessions.listing())
                    if argument and not (argument.isascii() and argument.isdigit() and 0 < len(argument) < 19):
                        ui.say("Enter a numeric conversation ID.")
                        continue
                    ident = int(argument) if argument else ui.number("Conversation ID")
                    if verb == "/resume":
                        memory.open(ident)
                        ui.say(f"Resumed conversation #{ident}.")
                    else:
                        target = sessions.deletion_target(ident)
                        deadline = monotonic() + settings.pending_action_timeout
                        answer = ui.ask(f"Delete conversation #{ident} ({target[3]}) and its messages? [y/N]")
                        confirmed = answer.casefold() in ("y", "yes", "confirm", "हाँ", "haan")
                        if confirmed and monotonic() < deadline:
                            memory.delete(target, confirmed=True)
                            ui.say("Conversation deleted.")
                        else:
                            ui.say("Conversation kept.")
            elif command == "/analyze":
                analyzing = not analyzing
                if chat:
                    chat.cancel()
                ui.say("Intent analysis on. Enter a message to interpret." if analyzing else "Chat on.")
            elif command == "/debug":
                debug = not debug
                ui.say(f"Analysis debug {'on' if debug else 'off'}.")
            elif command == "/model":
                ui.say(f"Model: {model}")
            elif command == "/status":
                status()
            elif command == "/clear":
                if memory:
                    memory.clear()
                elif service:
                    service.clear()
                if chat:
                    chat.cancel()
                ui.say("Conversation cleared.")
            elif command == "/cancel":
                if chat:
                    chat.cancel()
                ui.say("Pending action cancelled.")
            elif chat and not analyzing and (command in ("/applications", "/dashboard") or verb == "/correct" or not command.startswith("/")):
                result = chat.handle(prompt)
                ui.say(result.message, "cyan" if result.success else "yellow")
                if result.data:
                    ui.say(json.dumps(result.data, ensure_ascii=False, indent=2, default=str))
                if debug:
                    ui.say(json.dumps(chat.debug, ensure_ascii=False, default=str))
            elif command.startswith("/"):
                ui.say("Unknown command. Enter /help.")
            elif analyzing:
                if safe(prompt) != prompt:
                    ui.say("Credential-like content omitted.")
                    continue
                analysis = parser.analyze(prompt)
                result = analysis.result
                ui.say(f"Detected intent: {result.intent.value}", "bold cyan")
                ui.say(result.model_dump_json(indent=2, exclude_none=True))
                ui.say("Validation: Passed · Database action: Not executed")
                if debug:
                    ui.say(f"Method: {analysis.method} · {analysis.seconds:.3f}s")
                    ui.say(f"Model calls: {analysis.model_calls} · Diagnostics: {len(analysis.errors)}")
            elif prompt:
                reply = service.ask(prompt)
                ui.say("AI: " + reply.text)
                usage = f" · {reply.output_tokens} output tokens" if reply.output_tokens is not None else ""
                ui.say(f"{reply.seconds:.2f}s{usage} · No database action", "dim")
        except (LLMError, ServiceError) as exc:
            ui.say(str(exc), "red")
        except KeyboardInterrupt:
            ui.say("Generation or input interrupted. Returning to the tracker.", "yellow")
            return
