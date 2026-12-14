import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from handoff import handoff


class Handoff(unittest.TestCase):
    def setUp(self):
        self.snap={"project_id":"demo","revision":2,"issues":{"A":{"modules":[{"id":"top","hash":"a"*64}]}}}
        self.row={"id":"E01","issue_id":"A","module_id":"top","kind":"text","field":"headline",
                  "before":"本文","after":"修正済み","approved":True,"send":True}
        self.notes={"project_id":"demo","revision":2,"comments":[self.row]}

    def test_whitelist(self):
        out=handoff(self.snap,self.notes)["comments"][0]
        self.assertEqual(out["module_hash"],"a"*64)
        self.assertNotIn("approved",out)
        self.assertNotIn("send",out)

    def test_project_binding(self):
        for k,v in (("project_id","other"),("revision",3),("revision",True)):
            with self.assertRaises(ValueError): handoff(self.snap,{**self.notes,k:v})

    def test_id_and_module(self):
        for k,v in (("module_id","other"),("issue_id","other"),("id",""),("module_hash","b"*64)):
            with self.assertRaises(ValueError):
                handoff(self.snap,{**self.notes,"comments":[{**self.row,k:v}]})
        self.notes["comments"]*=2
        with self.assertRaises(ValueError): handoff(self.snap,self.notes)

    def test_image(self):
        self.row.update(kind="image",content="视觉修改",image_sha256="b"*64)
        out=handoff(self.snap,self.notes)["comments"][0]
        self.assertNotIn("before",out)
        self.assertEqual(out["image_sha256"],"b"*64)
