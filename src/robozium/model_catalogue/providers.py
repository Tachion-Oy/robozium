"""Project model snapshot. Edit its JSON source and re-run inventory generate."""

from typing import TYPE_CHECKING as _TYPE_CHECKING
from roboz.endpoints.catalog import Catalog as _Catalog
from roboz.endpoints.adapters.openai_compatible import OpenAICompatibleAdapter as _OpenAICompatibleAdapter
from roboz.endpoints.specs import ChatModelSpec as _ChatModelSpec
from roboz.endpoints.specs import TranscriptionModelSpec as _TranscriptionModelSpec

_ROBOZ_ENDPOINTS_INVENTORY = {'schema_version': 1,
 'providers': {'openrouter': {'base_url': 'https://openrouter.ai/api/v1',
                              'api_key_env': 'OPENROUTER_API_KEY',
                              'timeout_s': 60.0,
                              'stream': True,
                              'models': {'z_ai__glm_5_3': {'model_id': 'z-ai/glm-5.3',
                                                           'max_context_tokens': 1048576,
                                                           'accepts_images': False,
                                                           'accepts_temperature': True,
                                                           'input_price_per_million_tokens': 0.0699,
                                                           'output_price_per_million_tokens': 1.4,
                                                           'output_format': 'json',
                                                           'endpoint_type': 'llm'},
                                         'z_ai__glm_5_3_flash': {'model_id': 'z-ai/glm-5.3-flash',
                                                                 'max_context_tokens': 1048576,
                                                                 'accepts_images': True,
                                                                 'accepts_temperature': True,
                                                                 'input_price_per_million_tokens': 0.0399,
                                                                 'output_price_per_million_tokens': 0.074,
                                                                 'output_format': 'json',
                                                                 'endpoint_type': 'llm'},
                                         'z_ai__glm_5_3_flashx': {'model_id': 'z-ai/glm-5.3-flashx',
                                                                  'max_context_tokens': 1048576,
                                                                  'accepts_images': True,
                                                                  'accepts_temperature': True,
                                                                  'input_price_per_million_tokens': 0.37,
                                                                  'output_price_per_million_tokens': 1.25,
                                                                  'output_format': 'json',
                                                                  'endpoint_type': 'llm'},
                                         'deepseek__deepseek_v4_1_flash_1017': {'model_id': 'deepseek/deepseek-v4.1-flash-1017',
                                                                                'max_context_tokens': 1048576,
                                                                                'accepts_images': True,
                                                                                'accepts_temperature': True,
                                                                                'input_price_per_million_tokens': 0.03,
                                                                                'output_price_per_million_tokens': 0.2,
                                                                                'output_format': 'json',
                                                                                'endpoint_type': 'llm'},
                                         'deepseek__deepseek_v4_pro_0813': {'model_id': 'deepseek/deepseek-v4-pro-0813',
                                                                            'max_context_tokens': 1048576,
                                                                            'accepts_images': False,
                                                                            'accepts_temperature': True,
                                                                            'input_price_per_million_tokens': 1.32,
                                                                            'output_price_per_million_tokens': 3.96,
                                                                            'output_format': 'json',
                                                                            'endpoint_type': 'llm'},
                                         'moonshotai__kimi_k3_1_pro': {'model_id': 'moonshotai/kimi-k3.1-pro',
                                                                       'max_context_tokens': 1048576,
                                                                       'accepts_images': True,
                                                                       'accepts_temperature': False,
                                                                       'input_price_per_million_tokens': 0.2403,
                                                                       'output_price_per_million_tokens': 8.4023,
                                                                       'output_format': 'json',
                                                                       'endpoint_type': 'llm'},
                                         'moonshotai__kimi_k3': {'model_id': 'moonshotai/kimi-k3',
                                                                 'max_context_tokens': 1048576,
                                                                 'accepts_images': True,
                                                                 'accepts_temperature': True,
                                                                 'input_price_per_million_tokens': 0.192,
                                                                 'output_price_per_million_tokens': 16.0,
                                                                 'output_format': 'json',
                                                                 'endpoint_type': 'llm'},
                                         'qwen__qwen4_max': {'model_id': 'qwen/qwen4-max',
                                                             'max_context_tokens': 1000000,
                                                             'accepts_images': True,
                                                             'accepts_temperature': True,
                                                             'input_price_per_million_tokens': 1.425,
                                                             'output_price_per_million_tokens': 4.275,
                                                             'output_format': 'json',
                                                             'endpoint_type': 'llm'},
                                         'qwen__qwen3_8_flash': {'model_id': 'qwen/qwen3.8-flash',
                                                                 'max_context_tokens': 1000000,
                                                                 'accepts_images': True,
                                                                 'accepts_temperature': True,
                                                                 'input_price_per_million_tokens': 0.15,
                                                                 'output_price_per_million_tokens': 0.47,
                                                                 'output_format': 'json',
                                                                 'endpoint_type': 'llm'},
                                         'minimax__minimax_m3_1_flash': {'model_id': 'minimax/minimax-m3.1-flash',
                                                                         'max_context_tokens': 1048576,
                                                                         'accepts_images': True,
                                                                         'accepts_temperature': True,
                                                                         'input_price_per_million_tokens': 0.075,
                                                                         'output_price_per_million_tokens': 0.3,
                                                                         'output_format': 'json',
                                                                         'endpoint_type': 'llm'},
                                         'google__gemini_4_argon': {'model_id': 'google/gemini-4-argon',
                                                                    'max_context_tokens': 1048576,
                                                                    'accepts_images': True,
                                                                    'accepts_temperature': True,
                                                                    'input_price_per_million_tokens': 2.0,
                                                                    'output_price_per_million_tokens': 10.0,
                                                                    'output_format': 'json',
                                                                    'endpoint_type': 'llm'},
                                         'google__gemini_4_neon': {'model_id': 'google/gemini-4-neon',
                                                                   'max_context_tokens': 1048576,
                                                                   'accepts_images': True,
                                                                   'accepts_temperature': True,
                                                                   'input_price_per_million_tokens': 3.0,
                                                                   'output_price_per_million_tokens': 15.0,
                                                                   'output_format': 'json',
                                                                   'endpoint_type': 'llm'},
                                         'anthropic__claude_sonnet_5_5': {'model_id': 'anthropic/claude-sonnet-5.5',
                                                                          'max_context_tokens': 1000000,
                                                                          'accepts_images': True,
                                                                          'accepts_temperature': False,
                                                                          'input_price_per_million_tokens': 2.0,
                                                                          'output_price_per_million_tokens': 10.0,
                                                                          'output_format': 'json',
                                                                          'endpoint_type': 'llm'},
                                         'openai__gpt_6_2_sol': {'model_id': 'openai/gpt-6.2-sol',
                                                                 'max_context_tokens': 1050000,
                                                                 'accepts_images': True,
                                                                 'accepts_temperature': False,
                                                                 'input_price_per_million_tokens': 2.0,
                                                                 'output_price_per_million_tokens': 10.0,
                                                                 'output_format': 'json',
                                                                 'endpoint_type': 'llm'},
                                         'x_ai__grok_4_7': {'model_id': 'x-ai/grok-4.7',
                                                            'max_context_tokens': 500000,
                                                            'accepts_images': True,
                                                            'accepts_temperature': True,
                                                            'input_price_per_million_tokens': 2.0,
                                                            'output_price_per_million_tokens': 6.0,
                                                            'output_format': 'json',
                                                            'endpoint_type': 'llm'}}},
               'cerebras': {'base_url': 'https://api.cerebras.ai/v1',
                            'api_key_env': 'CEREBRAS_API_KEY',
                            'timeout_s': 60.0,
                            'stream': True,
                            'models': {'gpt_oss_120b': {'model_id': 'gpt-oss-120b',
                                                        'max_context_tokens': 131072,
                                                        'accepts_images': False,
                                                        'accepts_temperature': True,
                                                        'input_price_per_million_tokens': 0.35,
                                                        'output_price_per_million_tokens': 0.75,
                                                        'output_format': 'text',
                                                        'endpoint_type': 'llm'}}},
               'groq': {'base_url': 'https://api.groq.com/openai/v1',
                        'api_key_env': 'GROQ_API_KEY',
                        'timeout_s': 60.0,
                        'stream': True,
                        'models': {'whisper_large_v3_turbo': {'model_id': 'whisper-large-v3-turbo',
                                                              'endpoint_type': 'transcription'}}}}}

if _TYPE_CHECKING:
    from roboz.llm import LLMEndpoint as _LLMEndpoint
    from roboz.llm import TranscriptionEndpoint as _TranscriptionEndpoint
    from roboz.endpoints.specs import ModelSpec as _ModelSpec

    class _openrouter_Catalog(_Catalog[_ChatModelSpec]):
        z_ai__glm_5_3: _LLMEndpoint
        z_ai__glm_5_3_flash: _LLMEndpoint
        z_ai__glm_5_3_flashx: _LLMEndpoint
        deepseek__deepseek_v4_1_flash_1017: _LLMEndpoint
        deepseek__deepseek_v4_pro_0813: _LLMEndpoint
        moonshotai__kimi_k3_1_pro: _LLMEndpoint
        moonshotai__kimi_k3: _LLMEndpoint
        qwen__qwen4_max: _LLMEndpoint
        qwen__qwen3_8_flash: _LLMEndpoint
        minimax__minimax_m3_1_flash: _LLMEndpoint
        google__gemini_4_argon: _LLMEndpoint
        google__gemini_4_neon: _LLMEndpoint
        anthropic__claude_sonnet_5_5: _LLMEndpoint
        openai__gpt_6_2_sol: _LLMEndpoint
        x_ai__grok_4_7: _LLMEndpoint

    openrouter: _openrouter_Catalog

    class _cerebras_Catalog(_Catalog[_ChatModelSpec]):
        gpt_oss_120b: _LLMEndpoint

    cerebras: _cerebras_Catalog

    class _groq_Catalog(_Catalog[_TranscriptionModelSpec]):
        whisper_large_v3_turbo: _TranscriptionEndpoint

    groq: _groq_Catalog
else:
    _namespace = globals()
    _spec_types = {_ChatModelSpec.endpoint_type: _ChatModelSpec, _TranscriptionModelSpec.endpoint_type: _TranscriptionModelSpec}
    for _name, _provider in _ROBOZ_ENDPOINTS_INVENTORY['providers'].items():
        _models = {}
        for _attribute, _record in _provider['models'].items():
            _values = _record.copy()
            _spec = _spec_types[_values.pop('endpoint_type')]
            _models[_attribute] = _spec(**_values)
        _settings = {_field: _provider[_field] for _field in ('base_url', 'api_key_env', 'timeout_s')}
        _namespace[_name] = _Catalog(
            adapter=_OpenAICompatibleAdapter(api_name=_name, **_settings),
            models=_models, stream=_provider['stream'],
        )

__all__ = ['openrouter', 'cerebras', 'groq']
