from trip_team.secrets_check import find_secrets


def test_detects_anthropic_key():
    assert len(find_secrets('x = "sk-ant-' + 'api03-abcdefghijklmnopqrstuv"')) == 1


def test_empty_env_line_clean():
    assert find_secrets("ANTHROPIC_API_KEY=") == []

