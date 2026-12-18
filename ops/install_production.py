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
    "test_trinity_unified_release.py": "3906e86624a0f0c6369aaeaf5c61195efc677e57ad61e1ee15c624d31ea4e37a",
    "ops/telegram_compact.py": "48c93ac01309580f98bfc475db9ab25c1031ba3c9f0d302370d2a64489289cae",
    "build_rs_rank.py": "f32c02b142a7afc76197d19b7e89f7075904ccd45455849d38fb3873ebf44b3c",
    "test_trinity_mobile_sort.js": "2f9d71bc44d0a415000c5e513363140e6b87808c3701b7621b8d4d4d68d723fd",
    "test_trinity_gem_returns.js": "4d55f66d3b1b89aa0c6ca9b4ca468080ca987459572fdfbdf80253816282ecad",
    "eligible_breadth.js": "e7d91106e637d83df53cf3a77b87ae91fc3be081161a0dd15d6c96efd57b3a67",
    "fyers_live_server.py": "c9d42f706d8c4aa9442eb42ded4f87960dac31af5f23a8741edf2457bee742af",
    "market_index_charts.js": "50b5a31c60f0a0d95268fb357b7c25b20791ff1773614a46127bf4fa5f7de890",
    "open_dashboard.py": "e763919cf5384a41ac5a28f708ab42eb615f1a7975225112a85b1ca894b346aa",
    "ops/check_v2_vm.py": "9472e98046245d983ae2ad14f6733a16be0746d80244d1b78756c8edce2fad22",
    "ops/phase7.sh": "c4d10619fc2345e97b4dcd7243040d027df360b4b788024726bae3b03420e083",
    "ops/production.py": "691b15f69f5010cdbe5015402c2cbb57f652fa73e27fdaa28393b88bb8322969",
    "ops/telegram_audit.py": "31c41b67de33012957406127315a4256a5afb5bf9b3854acefd77c54690e05b9",
    "ops/test_v2_browser.py": "12af16cb0b4e6517a20f7e3eb718811b4a51af8f3622329349b49bf04fc4ccba",
    "ops/test_v2_offline.sh": "2374e20247c1171cce60bc68dc59fedee45cba61c7b0c335e6aec9ceb3132328",
    "ops/trinity_fast.py": "168fe27716421c29bd0a9f123b67a61a486f298d32cc100358fecc747e28f33e",
    "ops/trinity_v2_release.py": "44103600abce5906a8e689ad1054d60dfbef6ec5bce76ddaf837ae2548245a89",
    "ops/v2-ledger.nginx.conf": "729da51066f45732ecb00d922444476cd7d00f1f8552d1e22ecd4d8c86657b6b",
    "ops/v2-release.json": "989535847d858511739cac6ea7f9bbfa652fb99bcf0a46b4f3ea9c75cdd48237",
    "ops/v2-two-users.nginx.conf": "cda141cdc94dada49c76cfe19dccf1182d4724ee8433a3c55ee1a90a085456ad",
    "price_chart.js": "4a5e9ec736a53ac8b31039fa784f1b54c65aea11118c0c6f3e0afe1c58905360",
    "rs_leadership.html": "0521a99441317781acacc7a8227ac1388756d00f0230f298ea29bf9deebcc900",
    "rsi_mini_chart.js": "b86faf73900dad6d89f44d52d211965f59a18612335b5a4b571ce15c67dbe0f4",
    "stock_eligibility.js": "a4cd9317ae5eb23f25e9ce1c8b9dfa3cbb1671fd88c37801aa921310f238db70",
    "strategy_g_glass.css": "f217a1d2c17369d16b2e0afe03b8fa857093f421df476e3526f1cb4eb453e79a",
    "strategy_g_layout.js": "10626b488788eac9459ae0557f7e27d0529176d8c675f05c99d036e9e40461c3",
    "strategy_g_layout.test.js": "8ef90659a63a9f77f4908128d9725b9e61cc59d63d82a45ca9bc808f13e711d6",
    "strategy_g_panel.js": "163cd0655c3fe2529f7364cb156aedb8a8ae1d3b4b772b77158544b73201319d",
    "strategy_g_panel.py": "78e529036fba222eaf1832f179e4b8a7eb6487189d2228e55e56126e61d887f1",
    "strategy_g_panel.test.js": "09aadce7eef3332f05cab0f74b3b01173cc219cbacdec18893919bd0c68844df",
    "test_fyers_live_server.py": "20e1fbe24e5ac684419c31d7f1c809b7bed5ce411ef56a760db690ac3774d586",
    "test_ops_hardening.py": "c9d022c9592cdd09b7d09b3a8b0effd3f81b08a3b4a51f1aacb90534b8454d40",
    "test_production.py": "a9f29179e1fbd1a821a05705895553d67ede4f4c80fa9621d340e9595878f22b",
    "test_trinity_auth.py": "c470277cd128be7a050ebdaaf9569b8c1650e93fb65bedcdeb9ce3c487b1eb05",
    "test_trinity_free_quotes.py": "9e0abf3e17205ad783bfc1991f9a6939cc461e4d044c2b35e5be14d53f52c6f1",
    "test_trinity_ledger.py": "2a518080c752646146a980e827c87397219212b7e21f1e50247669f922339c99",
    "test_trinity_navigation.py": "f0e443bb92e4a5fefcbdeab18b135fcc5ee8610095791124ea3bb0df90e80e8b",
    "test_trinity_release.py": "448793ae9aacc28690adfda6e6ee70f43f337d8a31219bc76791d90e6e05d7e5",
    "test_trinity_replay.js": "53d1cb57df141d2e460377cf58b510051b105e7592e4e2208b00ddb3a8ddc023",
    "test_trinity_status.js": "3ddd8041d74aa9a1d985aedeb03f47f5d13318ee3d1d876bbed1d1b144ce8917",
    "test_trinity_v2.py": "e314fd44bf22778f4b4054bd38c23095163ad04e3b804a65e80190111a6363d6",
    "test_trinity_v2_signal.js": "4edfa26380daf510f433c5c966cf4d476414295c9f0c73ebab09ff28246880bc",
    "test_v2_auth.js": "01408a3fb44b15fb4ad0bbe7756d3675f240e9026f62756e2dff94c679e0b09d",
    "test_v2_integration.js": "27ba3b9dda796806237a970f8410b6ef9a7a0c30a1d90bd3bcdc907e26da7ef8",
    "test_v2_routes.js": "f6058f25e24006612f53cb1ee8747f7476ebef65e244ee72f9a843c9ce90ae5d",
    "test_v2_telegram.py": "26f504a55be0c5c3ab95a0e3cbc9d615e3393bff52712d8f1a63fa42bdb610f9",
    "trinity_actual_portfolio.js": "d601cd6e8ce61ee065e61c2ba4e564128a811f742ab6408437efa4c34e876578",
    "trinity_actual_portfolio.test.js": "939ed4968e5b9664a2c542306a8369f5b4513162fc177c0a4a535b441c09fb76",
    "trinity_auth.py": "04fb712cd024905a614b534173d6e43b356b6b3b2f195451567add2a8f19326b",
    "trinity_backup.py": "8fa96bbe3dc0b74e5052921a90e5c708f92b1bfe6ae134ff2e88cf51f7b2fe03",
    "trinity_data_vault.py": "245bfceab52bc9a1c2f9d09e6d9361fc439a768a7fcf8f801aa3b85c2ccb6af7",
    "trinity_ema_monitor.js": "13fffe3b85727fc732b87ab7eabdfb44ab85cde81b2744e68ef52c5b57cd6523",
    "trinity_ema_monitor.test.js": "513a4b513693711b3a25b75d412fdf95843d1770d335acbca3de9793c4378580",
    "trinity_free_quotes.py": "c92440f9290bf24f21b45ec289a1c2d99cce6e1bfc6c6af564e13630f4d505ce",
    "trinity_ledger.py": "5dc5cdb973459d509ad57a092542eb2f789ae35a02d12f1224973c67efb00c1e",
    "trinity_login.html": "f32df0b44fda8169d80ba8aeb8b4a9782169e744b296df3abd3a0a21e38ee185",
    "trinity_market_header.js": "25a31f1c151cb9f56654f550554bb93fb0d17ad31aa9232f051b8d806eaecb15",
    "trinity_momentum_v2.html": "ea74e6065dc744692bd67ebfbf9813e3dd6dffba579cfdd6eeedd38b78a9de7f",
    "trinity_navigation.css": "607c3aa3d01bdf72157bd899da1603aa942a4eb51b1e0682486054ebbee5fd4d",
    "trinity_navigation.js": "c5f3cfa160e17f0801233f1c6427f3a1a2e0d66536f502fe6d2112e47e8196c1",
    "trinity_performance.css": "d57ae303f93552b7155fcca5189f20017bd5b652d022350181a6b7c572c7a2d8",
    "trinity_performance.js": "3df160c8e67b69ec070cdbfbb5e58b4cfc2591b6b410c2846fabd7cdb7748f1c",
    "trinity_performance.test.js": "96297f6d75452d69ee5c877a1cde8ccda8f04b288302308cff626663f72ecd28",
    "trinity_sessions.py": "74ec5a4760023534f05076f01b365f2a17962ce3fea3b3191a84c6ac214a933a",
    "trinity_status.js": "662fce0f8acdcaa83250d62489ef01afeafd93658ad4e0c199778782d1103879",
    "trinity_top_bar_layout.js": "c55e1333e65629f62782857d8352ac75ce9508c1b0a9a2fac4edd4552bf53d33",
    "trinity_top_bar_layout.test.js": "f0c13c586a81bcbaace86e7a37eed91282754274b6af1ec90b09eb7c2e16eab4",
    "trinity_v2_actual_portfolio.js": "ef916b1c84bd32f387216c1c097048ddee43f644a55d6ace3bb33e15b5217727",
    "trinity_v2_ema_monitor.js": "316347af7bb3d35bb664442a4531a202165e5cec3b2dbb020354f09d72936057",
    "trinity_v2_feed.py": "7ed54a1b63be053ccfb7e5c6983a6cdd65d669cd0d253681d8ce483d880f643a",
    "trinity_v2_free_quotes.js": "2d33ea649d570ed3a241f2301ac6e5b0d3e8e6f10ca2fdc6333f3b78f727bd6d",
    "trinity_v2_fresh_recommendations.js": "354177750e0253ed40f8f44f2b9bcf952da688e3812459fa81db5c25de2b3516",
    "trinity_v2_gold.css": "9dc86c6bf7a137af909d160d85aff6d5227a401d4a872e83d9ff1524249527e9",
    "trinity_v2_ledger.js": "03da84f671ef6a8f6bc5bd4391cab6887fc97a8cc8d91ad376d99c927cbb78fc",
    "trinity_v2_performance.js": "938cb7a01e49b4c6d901cee35af5f2da12fa20f6d416c0c6d8822a8344c65340",
    "trinity_v2_signal.js": "d3bce287e09006a652946fdd0c29a453bd26684f3d06eaf16142a5b6dfe48ab5",
    "trinity_v2_strategy_g_panel.js": "d699242faf86d215904d7694b872df1fbf82995d1a853fe5c8399d580b7cb1ea",
    "trinity_v2_telegram.py": "048cf236fe5a8caca89eca1aef2134365addd82bac919e39ab64a2046def2d68",
    "trinity_mid_history.py": "bc70ace410a1013fc15ec44c358885b3cd7528b2fd67e7da3d03de7dc3d08ac4",
    "trinity-app.webmanifest": "f62f768acf0ef31c54e964ac47e15a526ec7a07455c28eb409dee2e398e7b9cd",
    "trinity-icon-192.png": "aa7c7aa7f6aa2f775810093fc0ff04543517bae996130cb9fccff4c49e1709e6",
    "trinity-icon-512.png": "1303a40ab9fae159726946720f700f883b302feae2074ef2e9d15e05ae98975c",
    "test_trinity_mid_history.py": "80072d32620411e203bdbf78be3172dd84f26b0c9bb02e5d98ddfb8ee1ebfa32",
    "ops/trinity-http.nginx.conf": "0de90a0d06ee32f8c15c85d4e934409eb062505315a078d2c80de149e1a01888",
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
    if sys.argv[2:] in (["update-accounts"],["update-security"]):
        v=base/"v2"
        if not (v/"current").is_symlink() or not (v/"auth/users.sqlite3").is_file():
            raise SystemExit("Requires an active V2 installation")
        env.update(TRINITY_TWO_USER="1",TRINITY_AUTH_DIR=str(v/"auth"),TRINITY_ACCOUNTS_DIR=str(v/"accounts"),
                   PATH=str(v/"bin")+":"+env["PATH"],PYTHON=str(py))
        subprocess.run(["bash","ops/test_v2_offline.sh"],env=env,check=True)
        subprocess.run([py,"-Bu","ops/trinity_v2_release.py","deploy"],env=env,check=True)
        if sys.argv[2:]==["update-security"]:
            print("Security update activated; existing account credentials and pairing state retained.",flush=True)
            return
        print("Private registration codes for pending users only. Keep this output private.",flush=True)
        os.execve(py,[str(py),"-Bu","trinity_auth.py","pending-codes"],env)
    if len(sys.argv)!=2:
        raise SystemExit("Unknown installation option")
    os.execve(py,[str(py),"-Bu","ops/production.py"],env)

if __name__=="__main__":
    main(sys.argv[1])
