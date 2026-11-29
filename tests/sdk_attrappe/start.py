"""Startet den echten amw-sdk-arbeiter.py mit der SDK-Attrappe (tests/sdk_attrappe/claude_agent_sdk) statt des echten SDK –
für tests/test_sdk_motor.py: derselbe Weg wie mit sdk_python, nur ohne API. Argumente gehen unverändert durch."""
import os
import runpy
import sys

hier = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, hier)
sys.argv = [os.path.join(os.path.dirname(os.path.dirname(hier)), "amw-sdk-arbeiter.py"), *sys.argv[1:]]
runpy.run_path(sys.argv[0], run_name="__main__")
