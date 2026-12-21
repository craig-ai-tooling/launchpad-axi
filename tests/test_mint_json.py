"""Offline tests for `mint --json` and `provision --json`. No network: the
consumers/apply_op/cid layer is monkeypatched.
Run: python -m unittest discover -s tests
"""
import contextlib
import io
import json
import unittest

from launchpad_axi import cli


def run(argv):
    """Run the CLI in-process, return (stdout, exit_code)."""
    buf = io.StringIO()
    code = 0
    with contextlib.redirect_stdout(buf):
        try:
            cli.main(argv)
        except SystemExit as e:
            code = e.code
    return buf.getvalue(), code


class MintProvisionJsonTest(unittest.TestCase):
    def setUp(self):
        self._saved = (cli.cid, cli.apply_op)
        self.clients = {"acme": "usr_acme"}
        self.ops = []
        cli.cid = lambda name: self.clients.get(name)

        def fake_apply(fields, confirmed=True):
            self.ops.append((fields["op"], confirmed))
            if fields["op"] == "create_consumer":
                if confirmed:
                    self.clients[fields["display_name"]] = "usr_" + fields["display_name"]
                    return {"applied": True}
                return {"simulated": True}
            if fields["op"] == "create_token":
                if not confirmed:
                    return {"simulated": True}
                return {"applied": True, "id": "tok_1", "token": "lpai_" + fields["consumer"]}
            return {"error": "unexpected op"}

        cli.apply_op = fake_apply

    def tearDown(self):
        cli.cid, cli.apply_op = self._saved

    def test_mint_json_carries_ids_and_token(self):
        out, code = run(["mint", "acme", "ci-key", "--json"])
        self.assertEqual(code, 0)
        d = json.loads(out)
        self.assertEqual(d, {"client": "acme", "client_id": "usr_acme", "token_id": "tok_1",
                             "label": "ci-key", "expires_at": None, "token": "lpai_usr_acme"})

    def test_mint_json_passes_expiry_through(self):
        out, _ = run(["mint", "acme", "--expires", "2027-01-01T00:00:00Z", "--json"])
        self.assertEqual(json.loads(out)["expires_at"], "2027-01-01T00:00:00Z")

    def test_mint_text_output_unchanged(self):
        out, code = run(["mint", "acme"])
        self.assertEqual((out, code), ("lpai_usr_acme\n", 0))

    def test_mint_unknown_client_fails_without_json(self):
        out, code = run(["mint", "nobody", "--json"])
        self.assertEqual(out, "")
        self.assertIn("no such client", str(code))

    def test_mint_failure_exits_nonzero(self):
        cli.apply_op = lambda fields, confirmed=True: {"error": "denied"}
        out, code = run(["mint", "acme", "--json"])
        self.assertEqual(out, "")
        self.assertIn("failed", str(code))

    def test_provision_json_new_client(self):
        out, code = run(["provision", "newco", "--json"])
        self.assertEqual(code, 0)
        d = json.loads(out)  # stdout is exactly one JSON object
        self.assertTrue(d["created"])
        self.assertEqual(d["client_id"], "usr_newco")
        self.assertEqual(d["token_id"], "tok_1")
        self.assertEqual(d["token"], "lpai_usr_newco")
        self.assertEqual([o for o, _ in self.ops], ["create_consumer", "create_token"])

    def test_provision_json_existing_client_is_reused(self):
        out, _ = run(["provision", "acme", "--json"])
        d = json.loads(out)
        self.assertFalse(d["created"])
        self.assertEqual([o for o, _ in self.ops], ["create_token"])

    def test_provision_text_output_unchanged(self):
        out, code = run(["provision", "newco"])
        self.assertEqual(code, 0)
        self.assertEqual(out, "created: usr_newco (newco)\nlpai_usr_newco\n")

    def test_mint_dry_run_still_writes_nothing(self):
        out, _ = run(["mint", "acme", "--dry-run", "--json"])
        self.assertEqual(json.loads(out), {"simulated": True})
        self.assertEqual(self.ops, [("create_token", False)])


if __name__ == "__main__":
    unittest.main()
