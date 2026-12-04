"""Lightweight command discovery must work before numerical/media installation."""
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize('arguments',[['project','cast','--help'],['project','shots','--help']])
def test_cli_registration_does_not_import_optional_runtime_packages(arguments):
    # -S genuinely removes site-packages, rather than mocking an import result.
    result=subprocess.run([sys.executable,'-S','-m','aethercartoon',*arguments],
                          cwd=Path(__file__).resolve().parents[1],capture_output=True,text=True,timeout=15)
    assert result.returncode==0,result.stderr
    assert 'usage:' in result.stdout
