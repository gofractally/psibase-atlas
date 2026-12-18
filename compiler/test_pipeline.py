"""End-to-end checks using the shipped blind trial and a local Psibase history."""
import argparse, contextlib, io, shutil, tempfile, unittest
from pathlib import Path
import pipeline as app

class Compilation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.home=Path(cls.tmp.name)
        cls.out=cls.home/'work'
        db=cls.home/'cache.db'
        rev=app.read(app.HERE/'trial/manifest.json')['revision']
        inv=app.inventory.run(repo,rev,cls.out,db)
        cls.inv=inv
        cls.db=db
        app.catalog(repo,inv,cls.out)
        # Read inputs from the recorded run without invoking a model provider.
        for spec in app.read(app.HERE/'scope.json')['jobs']:
            folder=cls.out/'jobs'/spec['id']
            folder.mkdir(parents=True)
            for f in ('AGENT.md','read.py'):
                shutil.copyfile(app.HERE/f,folder/f)
            shutil.copyfile(app.ROOT/'GROUPING.md',folder/'GROUPING.md')
            (folder/'schema.json').write_bytes(app.inventory.encode(app.read(app.ROOT/'schema.json')))
            for f in ('task.json','result.json'):
                shutil.copyfile(app.HERE/'trial/jobs'/spec['id']/f,folder/f)
        shutil.copyfile(app.HERE/'trial/plan.json',cls.out/'plan.json')
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def test_index(self):
        inv=self.inv
        self.assertEqual(set(inv['files']),{p for p,_ in app.inventory.tree(repo,inv['revision'])})
        self.assertEqual(app.read(self.out/'catalog.json'),app.read(app.HERE/'trial/catalog.json'))
        self.assertEqual(app.read(self.out/'coverage.json'),app.read(app.HERE/'trial/coverage.json'))
        with contextlib.redirect_stdout(io.StringIO()) as log:
            warm=app.inventory.run(repo,inv['revision'],self.home/'warm',self.db)
        self.assertEqual(app.json.loads(log.getvalue())['misses'],0)
        self.assertEqual(app.digest(warm),app.digest(inv))
    def test_replay(self):
        expected=app.read(app.HERE/'trial/manifest.json')
        self.assertEqual(app.assemble(repo,self.out),expected)
        html=self.out/'compiled/index.html'
        before=html.read_bytes()
        app.assemble(repo,self.out)
        self.assertEqual(before,html.read_bytes())
        self.assertIn(b'No UI or CLI found',before)
    def test_invalid(self):
        path=self.out/'jobs/connect-app/result.json'
        original=path.read_bytes()
        def perturb(key):
            d=app.json.loads(original)
            s=d['scenarios'][0]['interactions'][0]
            if key=='revision':d['revision']='0'*40
            if key=='anchor':s['anchor']='NO-SUCH-EVIDENCE-719'
            if key=='conflict':d['components']['supervisor']['name']='New owner'
            if key=='sender':s['sender']='@phantom'
            return d
        try:
            for key,error in [('revision','stale'),('anchor','missing or ambiguous'),
                              ('conflict','conflicting participant'),('sender','access claim')]:
                with self.subTest(key=key),self.assertRaisesRegex(ValueError,error):
                    app.write(path,perturb(key))
                    app.assemble(repo,self.out)
        finally:path.write_bytes(original)
    def test_inputs(self):
        path=self.out/'jobs/connect-app/task.json'
        raw=path.read_bytes()
        try:
            path.write_bytes(raw+b' ')
            with self.assertRaisesRegex(ValueError,'input changed'):app.assemble(repo,self.out)
        finally:path.write_bytes(raw)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--repo',required=True,type=Path)
    repo=parser.parse_args().repo.resolve()
    unittest.main(argv=['test_pipeline'])
