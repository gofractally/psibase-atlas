"""Offline regression checks for reviewed modeling decisions. Run with unittest."""
import unittest
from copy import deepcopy
import atlas

class Decisions(unittest.TestCase):
    def setUp(self):
        self.cs=atlas.read(atlas.MODEL/'components.json')
        self.flows=atlas.read(atlas.MODEL/'account-access.json')['scenarios']

    def test_ownership(self):
        atlas.check_decisions(self.cs,self.flows)
        for rule in atlas.decisions['ownership']:
            path=rule['path']
            if path.endswith('/'):path+='renamed_helper.rs'
            candidate={**self.cs,'new-id':dict(name='Child',kind='Plugin',path=path)}
            with self.subTest(path=path),self.assertRaisesRegex(ValueError,'belongs to'):
                atlas.check_decisions(candidate,self.flows)

    def test_blind_results(self):
        recovery=atlas.bind_review(atlas.read(atlas.ROOT/'history/2159.json'))
        self.assertFalse(recovery['before']['scenarios'])
        after=recovery['after']
        self.assertFalse(any(c['kind'] in {'UI','CLI'} for c in after['components'].values()))
        self.assertEqual({f['entry']['kind'] for f in after['scenarios']},{'api','test'})
        for f in after['scenarios']:
            self.assertEqual(f['entry']['access']['app-user'],'notFound')
        example=atlas.bind_review(atlas.read(atlas.ROOT/'history/2455.json'))
        for side in ('before','after'):
            model=example[side]
            atlas.check_decisions(model['components'],model['scenarios'],historical=True)
            by_id={f['id']:f for f in model['scenarios']}
            self.assertEqual(by_id['expired']['name'],atlas.decisions['scenarios']['expired']['name'])
            self.assertEqual(by_id['disconnect-current-account']['entry']['kind'],'api')
            self.assertEqual(by_id['remove-browser-account']['entry']['kind'],'interface')
            self.assertEqual(by_id['expired']['interactions'][-1]['kind'],'handoff')

    def test_ambiguous_owner(self):
        example=atlas.read(atlas.ROOT/'history/2455.json')
        example['after']['components']['internal']={'path':'packages/user/Host/plugin/auth/src/helper.rs'}
        with self.assertRaisesRegex(ValueError,'same owner'):
            atlas.bind_review(example)

    def test_history_identity(self):
        example=atlas.read(atlas.ROOT/'history/2455.json')
        old,new=[example[k]['scenarios'] for k in ('before','after')]
        atlas.check_identity(old,new,{})
        changed=deepcopy(new)
        changed[0]['name']='A new title'
        with self.assertRaisesRegex(ValueError,'stable scenario names'):
            atlas.check_identity(old,changed,{})
        atlas.check_identity(old,changed,{changed[0]['id']:'Reviewed terminology change'})

    def test_recovery_entry(self):
        actors=atlas.read(atlas.MODEL/'actors.json')
        self.assertNotIn('@Recovery',actors)
        for f in self.flows:
            if f['id'] not in atlas.decisions['accessReview']:continue
            atlas.check_entry(f,actors,self.cs,['app-user'])
            self.assertIn(f['entry']['kind'],['api','test'])
            f['entry']['access']['app-user']='verified'
            with self.assertRaisesRegex(ValueError,'access claim'):
                atlas.check_entry(f,actors,self.cs,['app-user'])
            f['entry']['access']['app-user']='notFound'

    def test_interface_requires_evidence(self):
        f=self.flows[0]
        actors=atlas.read(atlas.MODEL/'actors.json')
        actors['@Mock']={'kind':'UI','name':'Unverified screen'}
        f['interactions'][0]['receiver']='@Mock'
        with self.assertRaisesRegex(ValueError,'access claim'):
            atlas.check_entry(f,actors,self.cs,['app-user'])

if __name__=='__main__':
    unittest.main()
