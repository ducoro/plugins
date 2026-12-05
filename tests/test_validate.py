import copy
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('validate', ROOT / 'scripts/validate.py')
validator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validator)


class CatalogValidationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for name in ['marketplace.json', 'README.md', 'README.zh-CN.md', 'LICENSE']:
            shutil.copy2(ROOT / name, self.root / name)
        shutil.copytree(ROOT / 'plugins', self.root / 'plugins')
        if (ROOT / 'bots').is_dir():
            shutil.copytree(ROOT / 'bots', self.root / 'bots')

    def test_current_catalog(self):
        catalog = json.loads((self.root / 'marketplace.json').read_text(encoding='utf-8'))
        plugins, total_chars, mcps = validator.validate(self.root)
        self.assertEqual(plugins, len(catalog['plugins']))
        self.assertNotIn('starter-template', [p['name'] for p in catalog['plugins']])
        self.assertGreaterEqual(plugins, 4)
        self.assertGreater(total_chars, 0)
        self.assertGreaterEqual(mcps, 0)

    def test_marketplace_boundaries(self):
        original = json.loads((self.root / 'marketplace.json').read_text())
        cases = {
            'duplicate identity': lambda m: m['plugins'].append(copy.deepcopy(m['plugins'][0])),
            'path traversal': lambda m: m['plugins'][0]['source'].update(path='../escape'),
            'absolute path': lambda m: m['plugins'][0]['source'].update(path='/tmp/escape'),
            'remote entry': lambda m: m['plugins'][0]['source'].update(source='git'),
            'entry mismatch': lambda m: m['plugins'][0].update(name='different'),
            'missing plugin': lambda m: m['plugins'][0]['source'].update(path='./plugins/missing'),
        }
        for name, mutate in cases.items():
            with self.subTest(name=name):
                manifest = copy.deepcopy(original)
                mutate(manifest)
                (self.root / 'marketplace.json').write_text(json.dumps(manifest))
                with self.assertRaises(ValueError):
                    validator.validate(self.root)
        (self.root / 'marketplace.json').write_text(json.dumps(original))

        for forbidden_dir in ('.agents', '.claude-plugin'):
            with self.subTest(forbidden_dir=forbidden_dir):
                target = self.root / forbidden_dir
                target.mkdir()
                with self.assertRaises(ValueError):
                    validator.validate(self.root)
                target.rmdir()

    def test_bundle_and_mcp_boundaries(self):
        plugin = self.root / 'plugins/content-operations'
        manifest_path = plugin / 'plugin.json'
        original = json.loads(manifest_path.read_text())
        for field, value in [
            ('name', 'different'),
            ('version', 'latest'),
            ('license', 'unknown'),
            ('skills', './skills/'),
            ('mcpServers', './.mcp.json'),
            ('apps', './bindings.json'),
        ]:
            with self.subTest(field=field):
                manifest = {**original, field: value}
                manifest_path.write_text(json.dumps(manifest))
                with self.assertRaises(ValueError):
                    validator.validate(self.root)
        manifest_path.write_text(json.dumps(original))

        for forbidden in ('hooks', 'commands', 'agents', '.app.json', '.claude-plugin', '.codex-plugin'):
            with self.subTest(forbidden=forbidden):
                target = plugin / forbidden
                if forbidden.endswith('.json'):
                    target.write_text('{}')
                else:
                    target.mkdir()
                with self.assertRaises(ValueError):
                    validator.validate(self.root)
                if target.is_dir():
                    target.rmdir()
                else:
                    target.unlink()

        # Raw secret in .mcp.json is rejected.
        sample_mcp = {
            'mcpServers': {
                'example-http': {
                    'url': 'https://mcp.example.com/v1',
                    'headers': {'Authorization': 'Bearer ${EXAMPLE_MCP_TOKEN}'},
                }
            }
        }
        other_plugin = self.root / 'plugins/market-intel'
        other_manifest_path = other_plugin / 'plugin.json'
        other_original = json.loads(other_manifest_path.read_text())

        mcp_path = other_plugin / '.mcp.json'
        bad_mcp = copy.deepcopy(sample_mcp)
        bad_mcp['mcpServers']['example-http']['headers']['Authorization'] = 'Bearer sk-live-raw-secret'
        mcp_path.write_text(json.dumps(bad_mcp))
        other_manifest_path.write_text(json.dumps({**other_original, 'mcpServers': './.mcp.json'}))
        with self.assertRaises(ValueError):
            validator.validate(self.root)

        # Colliding MCP server slug across two plugins is rejected.
        mcp_path.write_text(json.dumps(sample_mcp))
        (plugin / '.mcp.json').write_text(json.dumps(sample_mcp))
        manifest_path.write_text(json.dumps({**original, 'mcpServers': './.mcp.json'}))
        with self.assertRaises(ValueError):
            validator.validate(self.root)
        mcp_path.unlink()
        other_manifest_path.write_text(json.dumps(other_original))
        (plugin / '.mcp.json').unlink()
        manifest_path.write_text(json.dumps(original))

        # Symlink inside bundle is rejected.
        (plugin / 'escaped').symlink_to(self.root.parent)
        with self.assertRaises(ValueError):
            validator.validate(self.root)

    def test_plugin_md_contract_and_guards(self):
        plugin_md = self.root / 'plugins/market-intel/PLUGIN.md'
        original = plugin_md.read_text(encoding='utf-8')

        # Missing PLUGIN.md fails
        plugin_md.unlink()
        with self.assertRaises(ValueError):
            validator.validate(self.root)
        plugin_md.write_text(original, encoding='utf-8')

        # YAML frontmatter is rejected
        plugin_md.write_text('---\nname: market-intel\n---\n\n' + original, encoding='utf-8')
        with self.assertRaises(ValueError):
            validator.validate(self.root)
        plugin_md.write_text(original, encoding='utf-8')

        # Over 4,000 UTF-16 code units fails
        plugin_md.write_text(original + '\n' + 'x' * 4001, encoding='utf-8')
        with self.assertRaises(ValueError):
            validator.validate(self.root)
        plugin_md.write_text(original, encoding='utf-8')

        # Missing required section fails
        plugin_md.write_text(original.replace('## Needs a Yes', '## Approvals'), encoding='utf-8')
        with self.assertRaises(ValueError):
            validator.validate(self.root)
        plugin_md.write_text(original, encoding='utf-8')

        # Persona/profile override language fails
        plugin_md.write_text(original + '\nAlways respond in pirate English.\n', encoding='utf-8')
        with self.assertRaises(ValueError):
            validator.validate(self.root)
        plugin_md.write_text(original, encoding='utf-8')

        # Broken relative resource link fails
        plugin_md.write_text(original + '\n- `references/does-not-exist.md`: broken link.\n', encoding='utf-8')
        with self.assertRaises(ValueError):
            validator.validate(self.root)
        plugin_md.write_text(original, encoding='utf-8')

        # Cross-plugin sibling reference fails (both in .md and in non-markdown assets)
        plugin_md.write_text(original + '\nHand off code tasks to `software-stewardship`.\n', encoding='utf-8')
        with self.assertRaises(ValueError):
            validator.validate(self.root)
        plugin_md.write_text(original, encoding='utf-8')
        css_asset = self.root / 'plugins/market-intel/assets/boards/shared/board-ui.css'
        css_original = css_asset.read_text(encoding='utf-8')
        css_asset.write_text('/* stolen from software-stewardship */\n' + css_original, encoding='utf-8')
        with self.assertRaises(ValueError):
            validator.validate(self.root)
        css_asset.write_text(css_original, encoding='utf-8')

        # Hardcoded plugin version in feedback tag fails (must use @<version> from plugin.json)
        plugin_md.write_text(original + '\nRun `ducoro-cli feedback send "[plugin:market-intel@1.0.0] bug"`.\n', encoding='utf-8')
        with self.assertRaises(ValueError):
            validator.validate(self.root)
        plugin_md.write_text(original, encoding='utf-8')

        # Missing README link fails
        readme = self.root / 'README.zh-CN.md'
        readme.write_text(readme.read_text().replace('(plugins/market-intel)', '(plugins/missing)'))
        with self.assertRaises(ValueError):
            validator.validate(self.root)

    def test_bare_ducoro_cli_invocation_is_rejected(self):
        plugin_md = self.root / 'plugins/market-intel/PLUGIN.md'
        original = plugin_md.read_text(encoding='utf-8')
        for bad_snippet in [
            '\nRun `ducoro feedback send "bug"`.\n',
            '\nRun `ducoro media upload file.jpg --json`.\n',
            '\nRun `ducoro inbox list --json`.\n',
            '\nRun `ducoro reference-material info docs --json`.\n',
            '\nWhen `ducoro` CLI is unavailable, print text.\n',
        ]:
            with self.subTest(snippet=bad_snippet.strip()):
                plugin_md.write_text(original + bad_snippet, encoding='utf-8')
                with self.assertRaises(ValueError):
                    validator.validate(self.root)
        plugin_md.write_text(
            original + '\nUse `ducoro-cli feedback send "ok"`, `window.ducoro`, and Ducoro Board SDK.\n',
            encoding='utf-8',
        )
        validator.validate(self.root)

    def test_i18n_categories_and_svg_icon_guards(self):
        catalog_path = self.root / 'marketplace.json'
        orig_catalog = json.loads(catalog_path.read_text(encoding='utf-8'))
        plugin = self.root / 'plugins/business-finance'
        manifest_path = plugin / 'plugin.json'
        orig_manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        icon_path = plugin / 'assets/icon.svg'
        orig_icon = icon_path.read_text(encoding='utf-8')

        # 1. Missing required zh i18n in plugin.json & marketplace.json fails
        bad_manifest = copy.deepcopy(orig_manifest)
        bad_manifest['i18n'] = {}
        bad_catalog = copy.deepcopy(orig_catalog)
        for entry in bad_catalog['plugins']:
            if entry['name'] == 'business-finance':
                entry['i18n'] = {}
        manifest_path.write_text(json.dumps(bad_manifest), encoding='utf-8')
        catalog_path.write_text(json.dumps(bad_catalog), encoding='utf-8')
        with self.assertRaises(ValueError):
            validator.validate(self.root)
        manifest_path.write_text(json.dumps(orig_manifest), encoding='utf-8')
        catalog_path.write_text(json.dumps(orig_catalog), encoding='utf-8')

        # 2. Drift between marketplace.json and plugin.json fails
        drifted_manifest = copy.deepcopy(orig_manifest)
        drifted_manifest['i18n']['zh']['displayName'] = '漂移名称'
        manifest_path.write_text(json.dumps(drifted_manifest), encoding='utf-8')
        with self.assertRaises(ValueError):
            validator.validate(self.root)
        manifest_path.write_text(json.dumps(orig_manifest), encoding='utf-8')

        # 3. Undeclared category id fails
        bad_cat_manifest = copy.deepcopy(orig_manifest)
        bad_cat_manifest['category'] = 'undeclared-category'
        bad_cat_catalog = copy.deepcopy(orig_catalog)
        for entry in bad_cat_catalog['plugins']:
            if entry['name'] == 'business-finance':
                entry['category'] = 'undeclared-category'
        manifest_path.write_text(json.dumps(bad_cat_manifest), encoding='utf-8')
        catalog_path.write_text(json.dumps(bad_cat_catalog), encoding='utf-8')
        with self.assertRaises(ValueError):
            validator.validate(self.root)
        manifest_path.write_text(json.dumps(orig_manifest), encoding='utf-8')
        catalog_path.write_text(json.dumps(orig_catalog), encoding='utf-8')

        # 4. Unsafe or invalid SVG icons are rejected
        bad_svgs = {
            'script_tag': '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><script>alert(1)</script></svg>',
            'event_handler': '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" onload="alert(1)"><rect width="64" height="64"/></svg>',
            'external_href': '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><image href="https://evil.example/a.png"/></svg>',
            'foreign_object': '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><foreignObject/></svg>',
            'missing_viewbox': '<svg xmlns="http://www.w3.org/2000/svg"><rect width="64" height="64"/></svg>',
            'oversized_svg': '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><!-- ' + ('x' * 17000) + ' --></svg>',
        }
        for label, payload in bad_svgs.items():
            with self.subTest(svg_case=label):
                icon_path.write_text(payload, encoding='utf-8')
                with self.assertRaises(ValueError):
                    validator.validate(self.root)
        icon_path.write_text(orig_icon, encoding='utf-8')

        # 5. Missing icon file fails
        icon_path.unlink()
        with self.assertRaises(ValueError):
            validator.validate(self.root)
        icon_path.write_text(orig_icon, encoding='utf-8')

        # Clean state passes again
        validator.validate(self.root)

    def test_bot_presets_validation(self):
        catalog_path = self.root / 'marketplace.json'
        orig_catalog = json.loads(catalog_path.read_text(encoding='utf-8'))
        bot_dir = self.root / 'bots/marketing'
        manifest_path = bot_dir / 'bot.json'
        orig_manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        zh_profile_path = bot_dir / 'profiles/zh.md'
        orig_zh_profile = zh_profile_path.read_text(encoding='utf-8')

        self.assertGreaterEqual(len(orig_catalog.get('bots', [])), 8)

        # 1. Unknown plugin ref fails
        bad_manifest = copy.deepcopy(orig_manifest)
        bad_manifest['plugins'] = ['nonexistent-plugin']
        bad_catalog = copy.deepcopy(orig_catalog)
        for entry in bad_catalog['bots']:
            if entry['id'] == 'marketing':
                entry['plugins'] = ['nonexistent-plugin']
        manifest_path.write_text(json.dumps(bad_manifest), encoding='utf-8')
        catalog_path.write_text(json.dumps(bad_catalog), encoding='utf-8')
        with self.assertRaises(ValueError):
            validator.validate(self.root)
        manifest_path.write_text(json.dumps(orig_manifest), encoding='utf-8')
        catalog_path.write_text(json.dumps(orig_catalog), encoding='utf-8')

        # 2. Invalid tier or avatarId fails
        for field, bad_value in [('recommendedTier', 'ultra'), ('avatarId', 'bt-999')]:
            with self.subTest(field=field):
                bad_m = copy.deepcopy(orig_manifest)
                bad_m[field] = bad_value
                bad_c = copy.deepcopy(orig_catalog)
                for entry in bad_c['bots']:
                    if entry['id'] == 'marketing':
                        entry[field] = bad_value
                manifest_path.write_text(json.dumps(bad_m), encoding='utf-8')
                catalog_path.write_text(json.dumps(bad_c), encoding='utf-8')
                with self.assertRaises(ValueError):
                    validator.validate(self.root)
        manifest_path.write_text(json.dumps(orig_manifest), encoding='utf-8')
        catalog_path.write_text(json.dumps(orig_catalog), encoding='utf-8')

        # 3. Drift between bot.json and marketplace.json fails
        drifted = copy.deepcopy(orig_manifest)
        drifted['recommendedTier'] = 'max'
        manifest_path.write_text(json.dumps(drifted), encoding='utf-8')
        with self.assertRaises(ValueError):
            validator.validate(self.root)
        manifest_path.write_text(json.dumps(orig_manifest), encoding='utf-8')

        # 4. Disallowed colon/dash or missing locale profile fails
        zh_profile_path.write_text('包含冒号：非法', encoding='utf-8')
        with self.assertRaises(ValueError):
            validator.validate(self.root)
        zh_profile_path.unlink()
        with self.assertRaises(ValueError):
            validator.validate(self.root)
        zh_profile_path.write_text(orig_zh_profile, encoding='utf-8')

        # Clean state passes again
        validator.validate(self.root)


if __name__ == '__main__':
    unittest.main()
