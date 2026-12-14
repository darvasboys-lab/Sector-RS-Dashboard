"""Pinned bootstrap. Fetch only tested release inputs, never the whole repository."""
import concurrent.futures
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

FILES = {
    "eligible_breadth.js": "e7d91106e637d83df53cf3a77b87ae91fc3be081161a0dd15d6c96efd57b3a67",
    "fyers_live_server.py": "c9d42f706d8c4aa9442eb42ded4f87960dac31af5f23a8741edf2457bee742af",
    "market_index_charts.js": "50b5a31c60f0a0d95268fb357b7c25b20791ff1773614a46127bf4fa5f7de890",
    "open_dashboard.py": "e763919cf5384a41ac5a28f708ab42eb615f1a7975225112a85b1ca894b346aa",
    "ops/check_v2_vm.py": "9472e98046245d983ae2ad14f6733a16be0746d80244d1b78756c8edce2fad22",
    "ops/phase7.sh": "b19ef16b582bb0958cff2004cadaaa50b1112b31c5ae358b1d45dc3f2ea64f8b",
    "ops/production.py": "691b15f69f5010cdbe5015402c2cbb57f652fa73e27fdaa28393b88bb8322969",
    "ops/telegram_audit.py": "31c41b67de33012957406127315a4256a5afb5bf9b3854acefd77c54690e05b9",
    "ops/test_v2_browser.py": "8ae854901b17f9c7a0dd5f38a2c9044d275496aacaed75dd05cd99292bd79719",
    "ops/test_v2_offline.sh": "9c64a45bd56f92537d277106272d27473be19be4c8e630ed57d7e37e134aa8b0",
    "ops/trinity_fast.py": "168fe27716421c29bd0a9f123b67a61a486f298d32cc100358fecc747e28f33e",
    "ops/trinity_v2_release.py": "2a671583e1b7eb851914d4fb5ec53401b72118435074a62ca56ffe7af4b07ad2",
    "ops/v2-ledger.nginx.conf": "729da51066f45732ecb00d922444476cd7d00f1f8552d1e22ecd4d8c86657b6b",
    "ops/v2-release.json": "3c15c56f0b98e544d9e691428f57f38a41bcb5eff854f13e3f222bde2a448f4c",
    "ops/v2-two-users.nginx.conf": "7cfd3b17420ae38fd06fc10ea111d07e8a1d797d86fc56f101c18c598e44b429",
    "price_chart.js": "a31ca26e44fc1828c2b61834966ee914e9f1a4ef9a9f76d816833f1c7ee69e38",
    "rs_leadership.html": "34af02300a4430842b17d2010a6103b9d4813e9288ca74f7cdfe457b919c32c6",
    "rsi_mini_chart.js": "b86faf73900dad6d89f44d52d211965f59a18612335b5a4b571ce15c67dbe0f4",
    "stock_eligibility.js": "a4cd9317ae5eb23f25e9ce1c8b9dfa3cbb1671fd88c37801aa921310f238db70",
    "strategy_g_glass.css": "f217a1d2c17369d16b2e0afe03b8fa857093f421df476e3526f1cb4eb453e79a",
    "strategy_g_layout.js": "10626b488788eac9459ae0557f7e27d0529176d8c675f05c99d036e9e40461c3",
    "strategy_g_layout.test.js": "8ef90659a63a9f77f4908128d9725b9e61cc59d63d82a45ca9bc808f13e711d6",
    "strategy_g_panel.js": "163cd0655c3fe2529f7364cb156aedb8a8ae1d3b4b772b77158544b73201319d",
    "strategy_g_panel.py": "78e529036fba222eaf1832f179e4b8a7eb6487189d2228e55e56126e61d887f1",
    "strategy_g_panel.test.js": "09aadce7eef3332f05cab0f74b3b01173cc219cbacdec18893919bd0c68844df",
    "test_production.py": "c22a61db1f2b9854206427f419764eb177561c8641b51d10135087f52e3a4a2c",
    "test_trinity_auth.py": "72532c6bbc1ecb253584cc3de2478010629ff062620932d7cc42494c8195fcf8",
    "test_trinity_free_quotes.py": "d7a6bbef105acf828d8ab197b6b07337f2d890da1372a2ae9d79265d57c254d8",
    "test_trinity_ledger.py": "fca495cd3acbf28afc990c0f315ad7efcd528c37f1109d1a5022067c70de0a44",
    "test_trinity_navigation.py": "f0e443bb92e4a5fefcbdeab18b135fcc5ee8610095791124ea3bb0df90e80e8b",
    "test_trinity_release.py": "791dfdb8193b7b8473e89ea246172ce9243f1eaf82525e67fb794f54b819d792",
    "test_trinity_replay.js": "53d1cb57df141d2e460377cf58b510051b105e7592e4e2208b00ddb3a8ddc023",
    "test_trinity_status.js": "6ed828038fd3f1e22289a28fdca0d15435f328bd475875f371c7cb74971a3b87",
    "test_trinity_v2.py": "e314fd44bf22778f4b4054bd38c23095163ad04e3b804a65e80190111a6363d6",
    "test_trinity_v2_signal.js": "4edfa26380daf510f433c5c966cf4d476414295c9f0c73ebab09ff28246880bc",
    "test_v2_auth.js": "01408a3fb44b15fb4ad0bbe7756d3675f240e9026f62756e2dff94c679e0b09d",
    "test_v2_integration.js": "dad63ae77e569eec1a49f3e5447cb574417d6ef6a9e9c25e0f7eebc3da267528",
    "test_v2_routes.js": "ca1f3a9e294bec9883a3fd33cc428be5449d0cd1a7d1c4494eac4e3e21375ac8",
    "test_v2_telegram.py": "e16d244c2791848e71385c98e35a8193fc886f4335a1b79ad781a4a3394849ae",
    "trinity_actual_portfolio.js": "d601cd6e8ce61ee065e61c2ba4e564128a811f742ab6408437efa4c34e876578",
    "trinity_actual_portfolio.test.js": "939ed4968e5b9664a2c542306a8369f5b4513162fc177c0a4a535b441c09fb76",
    "trinity_auth.py": "48a493aae7219a6875a27081ec648a46a3577d3a65ea0ffa6651e895b204b444",
    "trinity_backup.py": "8fa96bbe3dc0b74e5052921a90e5c708f92b1bfe6ae134ff2e88cf51f7b2fe03",
    "trinity_data_vault.py": "245bfceab52bc9a1c2f9d09e6d9361fc439a768a7fcf8f801aa3b85c2ccb6af7",
    "trinity_ema_monitor.js": "13fffe3b85727fc732b87ab7eabdfb44ab85cde81b2744e68ef52c5b57cd6523",
    "trinity_ema_monitor.test.js": "513a4b513693711b3a25b75d412fdf95843d1770d335acbca3de9793c4378580",
    "trinity_free_quotes.py": "0d367f2748eb826d0a82bcaabc95c4840f907fd350f41955e81bdb4614581d9b",
    "trinity_ledger.py": "75522a5abdb045f6e0be73eec0073dcd9e119ab7b2548350438568579724f1e8",
    "trinity_login.html": "4db051de5f0889329d6fa393cc06d1adf32799bf867ef61095949af1b8ceab79",
    "trinity_market_header.js": "25a31f1c151cb9f56654f550554bb93fb0d17ad31aa9232f051b8d806eaecb15",
    "trinity_momentum_v2.html": "ea74e6065dc744692bd67ebfbf9813e3dd6dffba579cfdd6eeedd38b78a9de7f",
    "trinity_navigation.css": "bb18b881c3a6b522f26048e16a0c36dbaa21bf285b00cbbf4c937486d2a50cff",
    "trinity_navigation.js": "8076e74a4fba00e42cb166d050d906bc3d93e4ec4e7d53f1f78308307b489609",
    "trinity_performance.css": "d57ae303f93552b7155fcca5189f20017bd5b652d022350181a6b7c572c7a2d8",
    "trinity_performance.js": "3df160c8e67b69ec070cdbfbb5e58b4cfc2591b6b410c2846fabd7cdb7748f1c",
    "trinity_performance.test.js": "96297f6d75452d69ee5c877a1cde8ccda8f04b288302308cff626663f72ecd28",
    "trinity_sessions.py": "74ec5a4760023534f05076f01b365f2a17962ce3fea3b3191a84c6ac214a933a",
    "trinity_status.js": "49174e0daca0b4b283a03c8b3816da445880e1c21212e8b38915fe04b8d57569",
    "trinity_top_bar_layout.js": "c55e1333e65629f62782857d8352ac75ce9508c1b0a9a2fac4edd4552bf53d33",
    "trinity_top_bar_layout.test.js": "f0c13c586a81bcbaace86e7a37eed91282754274b6af1ec90b09eb7c2e16eab4",
    "trinity_v2_actual_portfolio.js": "ef916b1c84bd32f387216c1c097048ddee43f644a55d6ace3bb33e15b5217727",
    "trinity_v2_ema_monitor.js": "316347af7bb3d35bb664442a4531a202165e5cec3b2dbb020354f09d72936057",
    "trinity_v2_feed.py": "55bb72c120fd1329f9d89b1bf1a56f6151ac2c8bb625fac526ece46327409b0f",
    "trinity_v2_free_quotes.js": "fd07f47d7448574c4a1ea1adb876ea4d2e1d7834f05cb01bc778d088090dd31e",
    "trinity_v2_fresh_recommendations.js": "0a387c08ecc6755070002c26333352072c9eeffc518ee9abae3a25b21757bb6b",
    "trinity_v2_gold.css": "1cc89776fbd35b5ba4fe7f0a53bb4d63b4aa11bda9b75bbe971af7abaaff067c",
    "trinity_v2_ledger.js": "02681a664122ef2c244edcab7146f0b8a2bdc34dfdf9151dd0970a4e6703ea19",
    "trinity_v2_performance.js": "938cb7a01e49b4c6d901cee35af5f2da12fa20f6d416c0c6d8822a8344c65340",
    "trinity_v2_signal.js": "cae532fc04fb6fdc191268690b967734219e4e4188cd5995fbe267d75f3f88e3",
    "trinity_v2_strategy_g_panel.js": "74e804c880d2174963c243da4fbe3f46f4621775fdabcdad77fc4e3bcd6c41b1",
    "trinity_v2_telegram.py": "f6862a2d5ca9a943a2e69ad7280892374389ca1da34182c012dda4aa81132b79"
}
def main(rev):
    if not re.fullmatch("[a-f0-9]{40}",rev) or not sys.stdout.isatty() or os.getuid()==0:
        raise SystemExit("Run from a private service-user SSH terminal with a pinned commit")
    os.umask(0o077)
    base=Path.home()/"Trinity"
    py=base/".venv311/bin/python"
    work=Path(tempfile.mkdtemp(prefix="production-",dir=base))
    (work/"ops").mkdir()
    prior=[p for p in base.glob("production-*") if p!=work and p.is_dir()
           and not p.is_symlink() and p.stat().st_uid==os.getuid()]
    def get(name):
        for folder in prior:
            source=folder/name
            if source.is_file() and not source.is_symlink() and source.stat().st_size<2000000:
                data=source.read_bytes()
                if hashlib.sha256(data).hexdigest()==FILES[name]:
                    (work/name).write_bytes(data)
                    return
        url=f"https://raw.githubusercontent.com/darvasboys-lab/Sector-RS-Dashboard/{rev}/{name}"
        path=work/name
        subprocess.run(["curl","-q","-fsSL","--proto","=https","--proto-redir","=https","--retry","3",
                        "--max-time","90",url,"-o",path],check=True)
        if hashlib.sha256(path.read_bytes()).hexdigest()!=FILES[name]:
            raise RuntimeError("Release checksum mismatch "+name)
    print("Preparing verified production package in",work,flush=True)
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        list(pool.map(get,FILES))
    print("Verified",len(FILES),"files",flush=True)
    os.chdir(work)
    env={k:v for k,v in os.environ.items() if not k.startswith(("NODE_","PYTHON","TRINITY_")) and k not in ("ENV","BASH_ENV")}
    if sys.argv[2:]==["update-accounts"]:
        v=base/"v2"
        if not (v/"current").is_symlink() or not (v/"auth/users.sqlite3").is_file():
            raise SystemExit("Requires an active V2 installation")
        env.update(TRINITY_TWO_USER="1",TRINITY_AUTH_DIR=str(v/"auth"),TRINITY_ACCOUNTS_DIR=str(v/"accounts"),
                   PATH=str(v/"bin")+":"+env["PATH"],PYTHON=str(py))
        subprocess.run(["bash","ops/test_v2_offline.sh"],env=env,check=True)
        subprocess.run([py,"-Bu","ops/trinity_v2_release.py","deploy"],env=env,check=True)
        print("Private registration codes for pending users only. Keep this output private.",flush=True)
        os.execve(py,[str(py),"-Bu","trinity_auth.py","pending-codes"],env)
    if len(sys.argv)!=2:
        raise SystemExit("Unknown installation option")
    os.execve(py,[str(py),"-Bu","ops/production.py"],env)

if __name__=="__main__":
    main(sys.argv[1])
