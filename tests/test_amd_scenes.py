"""Run against the AMD payload in a temporary checkout. No Docker or signed permit required."""
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import TestCase, mock
from tempfile import TemporaryDirectory
from core import cli, delivery, engines, helper, platform, recipes, scenes, spec

class AMDScenes(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.hw = platform.Platform(delivery.PROFILE_AMD, 'x86_64', vendor='amd')
        self.env = cli.Env(platform=self.hw, policy=platform.Policy(amd_enabled=True),
                           registry=Path(self.tmp.name), hf_home=Path(self.tmp.name),
                           meminfo=lambda: {'available':120 << 30}, engines={}, helper=mock.Mock())
        self.device = self.env.scene_catalog
        self.signed = {}
        for base in delivery.IDS:
            rid = self.device.recipe_id(base)
            component = NS(served_name=base, engine='llamacpp', role='chat')
            self.signed[rid] = NS(id=rid, memory_gib=8, components=[component])
        self.rows = [dict(id=x, state='ready', running=False) for x in self.signed]

    def test_scene_ids_and_order_are_common(self):
        expected = scenes.profiles(True)
        actual = scenes.profiles_for(self.env)
        self.assertEqual(list(actual), ['all','daily','code','media','kb'])
        for key, (title, tint, ids) in actual.items():
            self.assertEqual((title, tint), expected[key][:2])
            self.assertEqual(tuple(map(self.device.base_id, ids)), delivery.SCENES[key])

    def test_absent_catalog_keeps_cards(self):
        with mock.patch.object(cli, '_recipes', side_effect=recipes.RecipeError('absent')):
            result = cli.cmd_recipes(self.env)
        self.assertEqual(len(result['scenes']), 5)
        self.assertTrue(all(s['missing'] for s in result['scenes']))
        self.assertEqual(result['catalog']['error'], 'absent')

    def test_no_spark_fallback(self):
        self.assertEqual(self.env.recipe_dirs, [delivery.AMD_DIRECTORY])
        with self.assertRaisesRegex(SystemExit, 'amd-gfx1151-qwen4'):
            scenes.plan('daily', {'qwen4-35b-a3b':NS()}, self.env)

    @mock.patch.object(helper, '_check_gpu_permit', side_effect=helper.HelperError('expired'))
    @mock.patch.object(recipes, 'specs')
    def test_missing_and_blocked_are_distinct(self, build, permit):
        build.side_effect=lambda r,*a,**kw: [NS(id=r.id, port=18000, engine='llamacpp')]
        self.rows[next(i for i,r in enumerate(self.rows) if 'nemochonk' in r['id'])]['state']='missing'
        cards = {x['id']:x for x in scenes.catalog(self.signed.values(),self.rows,self.env)}
        self.assertIn('permit',cards['daily']['blocked'])
        self.assertTrue(cards['code']['missing'])
        self.assertNotIn('blocked', cards['code'])
        self.assertIn('one model', cards['media']['blocked'])
        with self.assertRaisesRegex(SystemExit, 'permit'):
            scenes.plan('daily', self.signed, self.env)
        self.env.helper.assert_not_called()

    @mock.patch.object(cli.activity, 'acquire')
    @mock.patch.object(cli, '_set_current')
    @mock.patch.object(scenes, 'start')
    @mock.patch.object(helper, '_check_gpu_permit')
    @mock.patch.object(recipes, 'specs')
    def test_permitted_start_resolves_exact_signed_recipe(self, build, permit, start, current, lock):
        s=NS(id='qwen4',port=18000,engine='llamacpp',served_name='test',role='chat')
        build.return_value=[s]
        with mock.patch.object(cli,'_recipes',return_value=(list(self.signed.values()),[])):
            cli.cmd_scene(NS(id='daily',action='start'),self.env)
        self.assertEqual(build.call_args.args[0].id,'amd-gfx1151-qwen4-35b-a3b')
        permit.assert_called_once_with(self.hw,s)
        start.assert_called_once_with([s],self.env)

    @mock.patch.object(cli.activity, 'acquire')
    def test_stop_still_works_with_no_permit(self, lock):
        with mock.patch.object(cli,'_recipes',return_value=(list(self.signed.values()),[])), \
             mock.patch.object(cli,'_matching',side_effect=lambda r,e:({r.id:r.id},[])):
            cli.cmd_scene(NS(id='media',action='stop'),self.env)
        self.assertEqual([c.args[0][1] for c in self.env.helper.call_args_list],
                         ['amd-gfx1151-pi-h3','amd-gfx1151-z-image-turbo'])

    def test_graceful_stop_only_for_amd64_cpu_image(self):
        for repo in ['scene-cpu', 'scene-cpu-amd64']:
            s=spec.Spec('test','bge-reranker','raytone/'+repo+'@sha256:'+'a'*64,'snapshot','test',18000,{}, {})
            args=engines.docker_argv(s,store='/models',cache='/cache',user=(10,10),groups=[])
            self.assertEqual('--stop-signal=SIGINT' in args,repo.endswith('-amd64'))
