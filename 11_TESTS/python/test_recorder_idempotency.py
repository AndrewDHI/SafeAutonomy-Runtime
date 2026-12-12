"""F01 durable exact-content de-duplication: disposable FS only.

No OpenClaw/live profile. Separate subprocesses simulate independent recorder
invocations including restart and lost output. All roots under TemporaryDirectory.
"""
import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from safeautonomy_runtime import learning_candidates as lc

CANDIDATE={"observation":"Synthetic integrity test", "interpretation":"Only a fixture",
           "evidence_reference":"synthetic:f01", "why_preserve":"Prevent duplicate"}
REMARK={"observation":"Synthetic integrity test", "evidence_reference":"synthetic:f01",
        "next_step":"Review only", "disposition":"no_action"}

class DurableRecorderTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.candidates=self.root.joinpath(*lc.DIRECTORY)
        self.candidates.mkdir(parents=True)
        self.remarks=self.root.joinpath(*lc.REMARK_DIRECTORY)
        self.remarks.mkdir(parents=True)
        (self.root/"AGENTS.md").write_text("UNCHANGED synthetic owner")
    def record(self,kind="candidate",content=None):
        contents=CANDIDATE if kind=="candidate" else REMARK
        raw=json.dumps(contents if content is None else content).encode()
        fn=lc.record_candidate if kind=="candidate" else lc.record_remark
        return fn(str(self.root),raw)
    def files(self,kind="candidate"):
        directory=self.candidates if kind=="candidate" else self.remarks
        prefix="lc-" if kind=="candidate" else "rm-"
        return list(directory.glob(prefix+"*.json"))
    def cli(self,kind,content):
        name="learning-candidate-record" if kind=="candidate" else "remark-record"
        env=os.environ.copy()
        env["PYTHONPATH"]=str(Path(__file__).resolve().parents[2]/"10_RUNTIME/python/src")
        r=subprocess.run([sys.executable,"-m","safeautonomy_runtime.cli",name,
                          "--authority-root",str(self.root)],
                         input=json.dumps(content),text=True,capture_output=True,
                         env=env,check=False,timeout=13)
        self.assertEqual(r.returncode,0,(r.stdout,r.stderr))
        return json.loads(r.stdout)

    def test_candidate_replay_same_content_and_reordered_keys(self):
        first=self.record()
        path=self.root/first["path"]
        digest=path.read_bytes()
        self.assertEqual(first["outcome"],"created")
        changed=dict(reversed(tuple(CANDIDATE.items())))
        second=self.record(content=changed)
        self.assertEqual(second["outcome"],"already_recorded")
        self.assertEqual(second["status"],"ok")
        self.assertEqual(second["changed"],"nothing")
        self.assertEqual(second["candidate_id"],first["candidate_id"])
        self.assertEqual(second["path"],first["path"])
        self.assertEqual(path.read_bytes(),digest)
        self.assertEqual(len(self.files()),1)
        self.assertEqual((self.root/"AGENTS.md").read_text(),"UNCHANGED synthetic owner")
        alternate=self.record(content={**CANDIDATE,"observation":"Distinct evidence"})
        self.assertEqual(alternate["outcome"],"created")
        self.assertNotEqual(alternate["candidate_id"],first["candidate_id"])
        self.assertEqual(len(self.files()),2)

    def test_process_restart_replay_candidate(self):
        first=self.cli("candidate",CANDIDATE)
        second=self.cli("candidate",dict(reversed(tuple(CANDIDATE.items()))))
        self.assertEqual(first["outcome"],"created")
        self.assertEqual(second["outcome"],"already_recorded")
        self.assertEqual(first["candidate_id"],second["candidate_id"])
        self.assertEqual(len(self.files()),1)

    def test_process_restart_replay_remark(self):
        first=self.cli("remark",REMARK)
        second=self.cli("remark",dict(reversed(tuple(REMARK.items()))))
        self.assertEqual(first["outcome"],"created")
        self.assertEqual(second["outcome"],"already_recorded")
        self.assertEqual(first["remark_id"],second["remark_id"])
        self.assertEqual(len(self.files("remark")),1)

    def test_concurrent_same_content_single_published_file(self):
        for kind in ("candidate","remark"):
            with self.subTest(kind=kind):
                with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                    results=list(pool.map(lambda _:self.record(kind),range(12)))
                self.assertEqual(sum(x["outcome"]=="created" for x in results),1,results)
                self.assertEqual(sum(x["outcome"]=="already_recorded" for x in results),11,results)
                self.assertEqual(len(self.files(kind)),1)
                self.assertEqual(len({x[kind+"_id"] for x in results}),1)
                self.assertEqual({x["changed"] for x in results},{"nothing",kind+"_created"})

    def test_lost_receipt_after_publication_is_reconciled(self):
        real_link=os.link
        def failure_after_link(*args,**kwargs):
            real_link(*args,**kwargs)
            raise OSError("synthetic crash after publication")
        with patch.object(lc.os,"link",side_effect=failure_after_link):
            first=self.record()
        self.assertEqual(first["outcome"],"indeterminate")
        self.assertFalse(first["retry"])
        self.assertEqual(len(self.files()),1)
        second=self.record()
        self.assertEqual(second["outcome"],"already_recorded")
        self.assertEqual(second["changed"],"nothing")
        self.assertEqual(len(self.files()),1)

    def test_matching_filename_wrong_content_does_not_claim_duplicate(self):
        first=self.record()
        p=self.root/first["path"]
        before=json.loads(p.read_text())
        before["status"]="active"  # synthetic tampering in disposable root
        p.write_text(json.dumps(before))
        os.chmod(p,0o600)
        damaged=p.read_bytes()
        retry=self.record()
        self.assertEqual((retry["status"],retry["outcome"],retry["changed"]),
                         ("denied","not_created","nothing"))
        self.assertEqual(p.read_bytes(),damaged)
        self.assertEqual(len(self.files()),1)

    def test_matching_filename_different_content_never_overwritten(self):
        fake_id="lc-"+"e"*32
        path=self.candidates/(fake_id+".json")
        path.write_text("old content")
        os.chmod(path,0o600)
        with patch.object(lc,"_stable_id",return_value=fake_id):
            result=self.record()
        self.assertEqual(result["outcome"],"not_created")
        self.assertEqual(path.read_text(),"old content")
        self.assertEqual(len(self.files()),1)

    def test_symlink_existing_filename_not_followed(self):
        fake_id="lc-"+"d"*32
        path=self.candidates/(fake_id+".json")
        path.symlink_to(self.root/"AGENTS.md")
        with patch.object(lc,"_stable_id",return_value=fake_id):
            result=self.record()
        self.assertEqual(result["outcome"],"not_created")
        self.assertEqual((self.root/"AGENTS.md").read_text(),"UNCHANGED synthetic owner")
        self.assertTrue(path.is_symlink())

    def test_secret_like_content_cannot_create_or_dedupe(self):
        for kind in ("candidate","remark"):
            data={**(CANDIDATE if kind=="candidate" else REMARK),
                  "observation":"sk-proj-"+"C"*32}
            for _ in range(2):
                r=self.record(kind,data)
                self.assertEqual((r["status"],r["outcome"]),("denied","not_created"))
            self.assertFalse(self.files(kind))
    def test_stable_id_domains_do_not_collide(self):
        same={"observation":"same"}
        self.assertNotEqual(lc._stable_id("lc",same),lc._stable_id("rm",same))
        self.assertRegex(lc._stable_id("lc",same),r"^lc-[a-f0-9]{32}$")

if __name__=="__main__":
    unittest.main()
