from .ansible import AnsibleEngine
from .base import EngineError
from .terraform import TerraformEngine

ENGINES = {
    "ansible": AnsibleEngine,
    "terraform": TerraformEngine,
}


def get_engine(name: str):
    engine = ENGINES.get(name)
    if engine is None:
        raise EngineError(f"不支持的执行引擎: {name}")
    return engine()
