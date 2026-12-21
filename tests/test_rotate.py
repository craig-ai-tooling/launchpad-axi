"""Offline tests for `rotate`. No network: cid/tokens/apply_op are monkeypatched.
Run: python -m unittest discover -s tests
"""
import contextlib
import io
import json
import unittest

from launchpad_axi import cli


def run(argv):
    """Run the CLI in-process, return (stdout, stderr, exit_code)."""
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            cli.main(argv)
        except SystemExit as e:
            code = e.code
    return out.getvalue(), err.getvalue(), code


class RotateTest(unittest.TestCase):
    def setUp(self):
        self._saved = (cli.cid, cli.tokens, cli.apply_op)
        self.ops = []
        self.fail_revoke = set()
        self.mint_ok = True
        cli.cid = lambda name: {"acme": "usr_acme"}.get(name)
        cli.tokens = lambda: [
            {"id": "tok_old1", "label": "key", "revoked": False, "consumer": "usr_acme"},
            {"id": "tok_old2", "label": "ci", "revoked": False, "consumer": "usr_acme"},
            {"id": "tok_dead", "label": "key", "revoked": True, "consumer": "usr_acme"},
            {"id": "tok_other", "label": "key", "revoked": False, "consumer": "usr_other"},
        ]

        def fake_apply(fields, confirmed=True):
            self.ops.append((fields["op"], fields.get("id"), confirmed))
            if fields["op"] == "create_token":
                if not confirmed:
                    return {"simulated": True}
                if not self.mint_ok:
                    return {"error": "denied"}
                return {"applied": True, "id": "tok_new", "token": "lpai_new"}
            if fields["op"] == "revoke_token":
                if fields["id"] in self.fail_revoke:
                    return {"error": "boom"}
                return {"applied": True}
            return {"error": "unexpected op"}

        cli.apply_op = fake_apply

    def tearDown(self):
        cli.cid, cli.tokens, cli.apply_op = self._saved

    def test_mints_then_revokes_only_this_clients_live_tokens(self):
        out, err, code = run(["rotate", "acme"])
        self.assertEqual(code, 0)
        self.assertEqual(out, "lpai_new\n")
        self.assertEqual(self.ops, [("create_token", None, True),
                                    ("revoke_token", "tok_old1", True),
                                    ("revoke_token", "tok_old2", True)])
        self.assertIn("revoked[2]{id}:", err)

    def test_json_output(self):
        out, _, code = run(["rotate", "acme", "ci-key", "--json"])
        self.assertEqual(code, 0)
        d = json.loads(out)
        self.assertEqual(d["token"], "lpai_new")
        self.assertEqual(d["token_id"], "tok_new")
        self.assertEqual(d["label"], "ci-key")
        self.assertEqual(d["revoked"], ["tok_old1", "tok_old2"])
        self.assertEqual(d["revoke_failed"], [])

    def test_failed_mint_revokes_nothing(self):
        self.mint_ok = False
        out, _, code = run(["rotate", "acme"])
        self.assertEqual(out, "")
        self.assertIn("nothing revoked", str(code))
        self.assertEqual([o[0] for o in self.ops], ["create_token"])

    def test_revoke_failure_still_prints_new_token_and_exits_1(self):
        self.fail_revoke = {"tok_old1"}
        out, err, code = run(["rotate", "acme"])
        self.assertEqual(code, 1)
        self.assertEqual(out, "lpai_new\n")
        self.assertIn("tok_old1,boom", err)
        self.assertEqual(self.ops[-1], ("revoke_token", "tok_old2", True))  # kept going

    def test_dry_run_writes_nothing(self):
        out, _, code = run(["rotate", "acme", "--dry-run"])
        self.assertEqual(code, 0)
        d = json.loads(out)
        self.assertEqual(d["would_revoke"], ["tok_old1", "tok_old2"])
        self.assertEqual(self.ops, [("create_token", None, False)])

    def test_unknown_client(self):
        _, _, code = run(["rotate", "nobody"])
        self.assertIn("no active client", str(code))
        self.assertEqual(self.ops, [])

    def test_client_with_no_prior_tokens(self):
        cli.tokens = lambda: []
        out, _, code = run(["rotate", "acme", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["revoked"], [])


if __name__ == "__main__":
    unittest.main()
