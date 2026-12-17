from collections import Counter

def summarize(lines):
    tally = Counter((s.rsplit('  |  ', 1)[-1] for s in lines))
    same = [s.split('  |  ')[0] for s in lines if s.endswith('双源美国')]
    return '\n'.join(['共检测 %d 个独立节点' % len(lines), '，'.join(('%s %d 个' % (k, n) for (k, n) in tally.items())), '两项均显示美国的节点', *same, '', '网页结果仅供参考，不能确认登录后的服务权限。ZZ 表示地区未知。', '连接失败47 表示跳转次数超限，连接失败28 表示请求超时。', '', '详细结果'])
