from pathlib import Path

import yaml


DEFAULT_CONFIG = Path(__file__).resolve().parent.parent.parent / 'configs' / 'default'


def load_config(path=None):
    root = Path(path).expanduser() if path else DEFAULT_CONFIG
    config = {}
    for group in ('cpu', 'bus', 'mem'):
        for component_path in sorted((root / group).glob('*.yaml')):
            with component_path.open(encoding='utf-8') as stream:
                loaded = yaml.safe_load(stream)
            # Empty YAML files parse to None; normalise to an empty dict so
            # callers can use .get() without guarding against None.
            config[component_path.stem] = loaded if loaded is not None else {}
    _validate(config)
    return config


def _validate(config, prefix=''):
    for name, value in config.items():
        path = '%s.%s' % (prefix, name) if prefix else name
        if isinstance(value, dict):
            _validate(value, path)
        elif name == 'frequency_mhz' and (not isinstance(value, (int, float)) or value <= 0):
            raise ValueError('%s must be a positive number' % path)
        elif name == 'clock_divider' and (not isinstance(value, (int, float)) or value <= 0):
            raise ValueError('%s must be a positive number' % path)
