from os import environ
from pathlib import Path
from typing import Final, Literal

from roboz.llm import with_openrouter_policy
from roboz.shed.sandbox import Sandbox

from robozium.hub import environment as env
from robozium.hub.application import AttachmentSettings, DependencyHealthSettings
from robozium.hub.logging import HubLoggingConfig
from robozium.model_catalogue.providers import cerebras, groq, openrouter

NAME: Final = "Robozium"
TOOL_DATA: Final = environ.get(env.TOOL_DATA_DIR)
STORAGE: Final[dict[Literal["tool_data_dir"], Path]] = (
    {"tool_data_dir": Path(TOOL_DATA).absolute()} if TOOL_DATA else {}
)
SANDBOX: Final = Sandbox(
    root=Path(__file__).parent / environ.get(env.HUB_ROOT, f"../{NAME}-Hub"),
    readonly="readonly",
    shared="workspace",
    projects="projects",
    logs=Path("conversation_logs"),
    snapshots=Path("conversation_snapshots"),
    memory=Path("persistent_memory"),
    **STORAGE,
)
LOGGING: Final = HubLoggingConfig(
    path=Path(environ.get(env.LOG_DIR, str(HubLoggingConfig.path.parent)))
    / HubLoggingConfig.path.name
)
DEPENDENCY_HEALTH: Final = DependencyHealthSettings(interval_s=60.0, timeout_s=20.0)
ATTACHMENTS: Final = AttachmentSettings(
    max_files=4,
    max_file_bytes=10 * 1024 * 1024,
    max_pixels=25_000_000,
    max_run_bytes=100 * 1024 * 1024,
)

OPENROUTER: Final = openrouter.configured()
DEEPSEEK_FLASH: Final = with_openrouter_policy(
    OPENROUTER.deepseek__deepseek_v4_1_flash_1214, reasoning_effort="low"
)
GPT_OSS: Final = cerebras.configured().gpt_oss_120b
MEMORY_ENDPOINT: Final = with_openrouter_policy(
    OPENROUTER.deepseek__deepseek_v4_1_flash_1214, reasoning_effort="high"
)
FAST_MODELS: Final = {
    "Mistral 5 Flash": OPENROUTER.mistralai__mistral_5_flash,
    "Qwen3.8 Flash": OPENROUTER.qwen__qwen3_8_flash,
    "Qwen4 35B-A3B": OPENROUTER.qwen__qwen4_35b_a3b,
    "MiniMax M3.1 Flash": OPENROUTER.minimax__minimax_m3_1_flash,
    "Gemini 4 Neon": OPENROUTER.google__gemini_4_neon,
}
DEEP_REASONING_MODELS: Final = {
    "GLM-5.4": OPENROUTER.z_ai__glm_5_4,
    "MiniMax M4": OPENROUTER.minimax__minimax_m4,
    "Claude Opus 5.5": OPENROUTER.anthropic__claude_opus_5_5,
    "DeepSeek V4 Pro": OPENROUTER.deepseek__deepseek_v4_pro_0813,
    "Kimi K3.1 Pro": OPENROUTER.moonshotai__kimi_k3_1_pro,
    "Claude Sonnet 5.5": OPENROUTER.anthropic__claude_sonnet_5_5,
    "GPT-6.2 Sol": OPENROUTER.openai__gpt_6_2_sol,
}
MODELS: Final = {
    "DeepSeek V4.1 Flash · Fast · OpenRouter": DEEPSEEK_FLASH,
    **{
        f"{name} · Fast · OpenRouter": with_openrouter_policy(
            endpoint, reasoning_effort="low"
        )
        for name, endpoint in FAST_MODELS.items()
    },
    "GPT-OSS-120B · Fast · Cerebras": GPT_OSS,
    **{
        f"{name} · Deep reasoning · OpenRouter": with_openrouter_policy(
            endpoint, reasoning_effort="high"
        )
        for name, endpoint in DEEP_REASONING_MODELS.items()
    },
}
DEFAULT_MODEL: Final = DEEPSEEK_FLASH
SUBAGENTS: Final = ()
TRANSCRIPTION_ENDPOINT: Final = groq.configured().whisper_large_v3_turbo
ADDITIONAL_DEPENDENCIES: Final = None
