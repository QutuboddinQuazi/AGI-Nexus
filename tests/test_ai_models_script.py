import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("ai_models", Path(__file__).resolve().parent.parent / "scripts" / "ai_models.py")
ai_models = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ai_models)


def test_choose_prefers_known_chat_models_and_skips_audio_and_guard():
    ids = ["whisper-large-v3", "llama-guard-4", "openai/gpt-oss-20b", "llama-3.3-70b-versatile", "playai-tts"]
    assert ai_models.choose_models(ids) == ["llama-3.3-70b-versatile", "openai/gpt-oss-20b"]


def test_choose_falls_back_to_any_chat_model():
    assert ai_models.choose_models(["whisper-x", "foo-chat", "bar-chat"]) == ["bar-chat", "foo-chat"]
    assert ai_models.choose_models(["whisper-x"]) == []


def test_save_models_replaces_only_the_models_line(tmp_path):
    env = tmp_path / ".env"
    env.write_text("A='1'\nAGI_NEXUS_AI_MODELS='old'\nB='2'\n")
    ai_models.save_models(env, ["m1", "m2"])
    text = env.read_text()
    assert "AGI_NEXUS_AI_MODELS='m1,m2'" in text and "old" not in text and "A='1'" in text and "B='2'" in text
    assert oct(env.stat().st_mode)[-3:] == "600"
