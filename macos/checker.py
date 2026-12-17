"""Mac Clash region diagnostics. Method inspired by https://github.com/tomato-ray/v2rayn-gemini-checker"""
import os, sys, subprocess as sp, json, socket, time, tempfile, re, html, concurrent.futures as cf, signal
from pathlib import Path
home = Path.home()
root = home / 'Library/Application Support/io.github.clash-verge-rev.clash-verge-rev'
core = next((str(d / 'Clash Verge.app/Contents/MacOS/verge-mihomo') for d in (Path('/Applications'), home / 'Applications') if (d / 'Clash Verge.app/Contents/MacOS/verge-mihomo').is_file()), None)
sock = '/var/run/clash-verge-service/users/%d/verge-mihomo.sock' % os.getuid()

def local(path):
    if not Path(sock).is_socket():
        sys.exit('未找到 Clash Verge 服务套接字，请启动 Clash Verge Rev 并检查服务模式。')
    return json.loads(sp.check_output(['/usr/bin/curl', '-q', '-fsS', '--noproxy', '*', '--unix-socket', sock, '-m', '4', 'http://localhost/' + path]))

def clean(s):
    return ''.join((c for c in str(s) if c.isprintable()))[:75]

def get(port, url):
    p = sp.run(['/usr/bin/curl', '-q', '-sS', '-L', '-b', '', '--max-redirs', '4', '--proto-redir', '=https', '--proxy', 'http://127.0.0.1:' + str(port), '--noproxy', '', '--compressed', '--connect-timeout', '5', '--max-time', '12', '-A', 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36', '-w', '%{http_code}', url], capture_output=True)
    if p.returncode == 47:
        args = list(p.args)
        pos = args.index('-A')
        del args[pos:pos + 2]
        p = sp.run(args, capture_output=True)
        if p.returncode == 47:
            return ('', '重定向过多')
    if p.returncode:
        return ('', '连接失败' + str(p.returncode))
    status = p.stdout[-3:].decode()
    if status != '200':
        return ('', 'HTTP ' + status)
    return (p.stdout[:-3].decode('utf8', 'replace'), '未知')

def parse(t, g, err='未知', gem_error='未知'):
    m = re.search('Country version:\\s*(?:</?[^>]+>\\s*)*([^<\\n]{1,65})<', t, re.I)
    country = clean(html.unescape(m[1]).strip()) if m else err
    err = gem_error
    m = re.search('"vXmutd"\\s*:\\s*"[^"]{0,32}\\\\"([A-Z]{2})\\\\"', g)
    iso = m[1] if m else err
    zone = re.search('"rtQCxc"\\s*:\\s*(-?\\d+)', g)
    result = '待核实'
    if country in ['China', 'Mainland China'] or iso == 'CN':
        result = '检测到中国大陆'
    elif country == 'United States' and iso == 'US':
        result = '双源美国'
    elif country == 'United States' and iso == 'ZZ':
        result = '仅条款页美国'
    return (country, iso, zone[1] if zone else '—', result)

def check(item):
    (name, port) = item
    (t, err) = get(port, 'https://policies.google.com/terms?hl=en')
    (g, gem_error) = get(port, 'https://gemini.google.com/app?hl=en')
    (country, iso, offset, result) = parse(t, g, err, gem_error)
    line = f'{clean(name)}  |  Google 条款 {country}  |  Gemini {iso}  |  时差字段 {offset}  |  {result}'
    print(line, flush=True)
    return line

def main():
    os.umask(63)
    mode = sys.argv[1] if len(sys.argv) > 1 else 'current'
    if mode not in ('current', 'us', 'all'):
        sys.exit('用法: checker.py [current|us|all]')
    live = local('configs')
    pool = local('proxies')['proxies']
    print('实时模式', live['mode'], '  TUN', live['tun']['enable'], '  节点选择', clean(pool.get('🚀节点选择', {}).get('now', '未知')))
    print('ZZ 表示地区不明确。网页结果不保证登录后的反重力可用。', flush=True)
    if not live.get('mixed-port'):
        sys.exit('请先启用 Clash Verge 混合代理端口。')
    current = check(('当前代理', live['mixed-port']))
    if mode == 'current':
        return
    if not core:
        sys.exit('未找到 Clash Verge.app 内置的 verge-mihomo。')
    if not Path('/usr/bin/ruby').exists():
        sys.exit('批量检测需要系统 Ruby。')
    data = json.loads(sp.check_output(['/usr/bin/ruby', '-ryaml', '-rjson', '-e', 'STDOUT.write(JSON.generate(YAML.safe_load(File.read(ARGV[0]),aliases:true).fetch("proxies"))) ', str(root / 'clash-verge.yaml')], stderr=sp.DEVNULL))
    nodes = [n for n in data if n['name'] in pool and (not n.get('dialer-proxy')) and (mode == 'all' or re.search('美国|🇺🇸|United States|\\bUS', n['name'], re.I))]
    if not nodes:
        sys.exit('没有匹配的独立节点。')
    items = []
    listeners = []
    for (i, n) in enumerate(nodes):
        while True:
            with socket.socket() as s:
                s.bind(('127.0.0.1', 0))
                port = s.getsockname()[1]
            if port not in [v for (k, v) in items]:
                break
        items.append((n['name'], port))
        listeners.append(dict(name='probe' + str(i), type='http', listen='127.0.0.1', port=port, proxy=n['name']))
    config = {'mode': 'rule', 'log-level': 'error', 'listeners': listeners, 'proxies': nodes, 'rules': ['MATCH,REJECT'], 'ipv6': False}
    with tempfile.TemporaryDirectory(prefix='region-check-') as d:
        f = Path(d) / 'check.json'
        f.write_text(json.dumps(config, ensure_ascii=False))
        proc = sp.Popen([core, '-d', d, '-f', str(f)], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
        try:
            for i in range(80):
                if proc.poll() != None:
                    sys.exit('临时内核启动失败。')
                try:
                    with socket.create_connection(('127.0.0.1', items[-1][1]), 0.2):
                        break
                except OSError:
                    time.sleep(0.1)
            else:
                sys.exit('临时内核超时。')
            f.unlink()
            print('独立检测', len(items), '个节点', flush=True)
            with cf.ThreadPoolExecutor(3) as ex:
                lines = list(ex.map(check, items))
        finally:
            proc.terminate()
            try:
                proc.wait(3)
            except sp.TimeoutExpired:
                proc.kill()
                proc.wait()
    reports = home / 'Library/Application Support/GeminiRegionChecker/Reports'
    reports.mkdir(parents=True, exist_ok=True)
    out = reports / time.strftime('检测结果-%Y%m%d-%H%M%S-{}.txt'.format(os.getpid()))
    from summary import summarize
    print(summarize(lines))
    out.write_text(summarize(lines) + '\n' + '网页地区参考，ZZ 表示未知，不能确认账号权限。\n' + '\n'.join([current] + lines) + '\n')
    print('报告已保存到', out)
if __name__ == '__main__':
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(1))
    signal.signal(signal.SIGHUP, lambda *a: sys.exit(1))
    try:
        main()
    except KeyboardInterrupt:
        sys.exit('已取消。')
    except (OSError, ValueError, KeyError, TypeError, sp.SubprocessError):
        sys.exit('读取配置或运行失败。请检查 Clash Verge 服务、配置文件权限和内核版本。')
