import os
from unittest.mock import patch
import LLM

def test_agent_config_is_local():
    env = {"QUANTUMFLOW_FRONTEND_BASE_URL":"https://frontend.invalid",
           "QUANTUMFLOW_FRONTEND_API_KEY":"fixture",
           "OPENAI_BASE_URL":"https://default.invalid","OPENAI_API_KEY":"default"}
    with patch.dict(os.environ,env,clear=True), patch("Model.load_codex_provider_config",return_value=None), patch("LLM.init_chat_model") as init:
        profile = LLM.ModelProfile("openai","test")
        LLM.build_chat_model(profile,"frontend")
        assert os.environ["OPENAI_BASE_URL"] == env["OPENAI_BASE_URL"]
        assert init.call_args.kwargs["base_url"] == env["QUANTUMFLOW_FRONTEND_BASE_URL"]
        assert init.call_args.kwargs["api_key"] == "fixture"
        LLM.build_chat_model(profile,"backend")
        assert init.call_args.kwargs["base_url"] == env["OPENAI_BASE_URL"]
        assert init.call_args.kwargs["api_key"] == "default"
        assert init.call_args.kwargs["max_retries"] == 0
        assert init.call_args.kwargs["timeout"] > 0
