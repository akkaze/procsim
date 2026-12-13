from pathlib import Path

import yaml


DEFAULT_CONFIG = Path(__file__).resolve().parent.parent.parent / 'configs' / 'default'


def load_config(path=None):
    root = Path(path).expanduser() if path else DEFAULT_CONFIG
    config = {}
    for group in ('cpu', 'bus', 'mem'):
        for component_path in sorted((root / group).glob('*.yaml')):
            with component_path.open(encoding='utf-8') as stream:
                config[component_path.stem] = yaml.safe_load(stream)
    _validate_frequencies(config)
    return config


def _validate_frequencies(config, prefix=''):
    for name, value in config.items():
        path = '%s.%s' % (prefix, name) if prefix else name
        if isinstance(value, dict):
            _validate_frequencies(value, path)
        elif name == 'frequency_mhz' and (not isinstance(value, (int, float)) or value <= 0):
            raise ValueError('%s must be a positive number' % path)
