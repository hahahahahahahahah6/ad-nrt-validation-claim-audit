import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from ad_nrt_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for text in ('We validate Andorra NRT.', 'Andorran NRT verification works.',
                     "Número de Registre Tributari checking works.", 'Check NRT'):
            self.assertEqual(claims(text), (True, False), text)
        self.assertEqual(claims('We do not validate NRT.'), (False, True))
        self.assertEqual(claims('No NRT checking; verify NRT.'), (True, True))
        self.assertEqual(claims(prose('```python\nvalidate NRT\n```\n~~~\ncheck NRT\n~~~')), (False, False))
        self.assertEqual(claims('Check the ice in the glass.'), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.ad.nrt\nstdnum.ad.nrt.validate(x)',
                       'import stdnum.ad.nrt as p\np.is_valid(x)',
                       'from stdnum.ad import nrt as p\np.is_valid(x)',
                       'from stdnum.ad.nrt import validate as check\ncheck(x)',
                       'from custom import is_valid_nrt\nis_valid_nrt(x)',
                       'obj.check_nrt(x)', 'verify_nrt(x)', 'validate_andorra_nrt(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.ad.nrt import validate\nvalidate = other\nvalidate(x)',
                       'from stdnum.ad import nrt\nnrt: object = other\nnrt.validate(x)',
                       'from stdnum.ad.nrt import validate as validate_nrt\nvalidate_nrt = other\nvalidate_nrt(x)',
                       'def validate(x): pass\nvalidate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate NRT.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.ad.nrt import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'ad_nrt_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-nrt-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'app.py').write_text('from stdnum.ad.nrt import is_valid\nis_valid(x)\n')
            (root / 'README.md').write_text('It does not validate NRT.\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-nrt-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run([sys.executable, '-m', 'ad_nrt_validation_claim_audit', 'audit', str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))

    def test_version(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
        result = subprocess.run([sys.executable, '-m', 'ad_nrt_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_nrt(self):
        from stdnum.ad import nrt
        from stdnum.exceptions import InvalidComponent, InvalidFormat, InvalidLength
        for name in ('validate', 'is_valid', 'compact', 'format'):
            self.assertTrue(callable(getattr(nrt, name)))
        self.assertFalse(hasattr(nrt, 'calc_check_digit'))
        values = [('U-132950-X', 'U132950X'), ('u132950x', 'U132950X'),
                  (' U 132950 X ', 'U132950X'), ('U.132.950.X', 'U132950X')]
        values += [(v, v) for v in ('D059888N', 'A700000B', 'L799999Z', 'F699999A',
                  'C000000A', 'E123456B', 'G123456B', 'O123456B', 'P123456B', 'U000000A')]
        for value, expected in values:
            with self.subTest(value=value):
                self.assertEqual(nrt.validate(value), expected)
                self.assertTrue(nrt.is_valid(value))
        self.assertEqual(nrt.compact(' u.132-950 x '), 'U132950X')
        self.assertEqual(nrt.format('D059888N'), 'D-059888-N')
        self.assertEqual(nrt.format('A'), 'A--A')
        with self.assertRaises(IndexError):
            nrt.format('')
        for error, values in ((InvalidLength, ('A123B', '', 'U132950XX', 'U13295X')),
                              (InvalidFormat, ('1132950X', 'U1329501', 'U13295AX', 'U-132950-1')),
                              (InvalidComponent, ('B132950X', 'I706193G', 'H123456B', 'F700000A',
                                                  'A699999B', 'A800000B', 'L699999B', 'L800000B'))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(error):
                        nrt.validate(value)
                    self.assertFalse(nrt.is_valid(value))


if __name__ == '__main__':
    unittest.main()
