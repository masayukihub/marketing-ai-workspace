"""Read-only triage. Recommendations never authorize tool execution."""
import argparse
import json
import re
from pathlib import Path
import yaml

ROOT=Path(__file__).resolve().parents[1]
POLICY=ROOT/'operator/task-routing.yaml'
def route(request, *, project=False, sensitive=False):
    q=request.strip().casefold()
    if not q:
        raise ValueError('任务不能为空')
    def has(pattern):
        return bool(re.search(pattern,q))
    policy=yaml.safe_load(POLICY.read_text(encoding="utf8"))
    out={'tier':'specialist','entry':None,'module':None,'review':[],
         'can_write':False,'can_publish':False}
    continuation=has(r'继续|下一步|上次|接着|resume|沿用旧')
    external=has(r'发送|发布|上传|发给|写回|上线|同步到|覆盖|删除|发出|提交|权限|寄样|投放|配信|publish|send|deploy')
    commercial=has(r'优惠|价格|折扣|报价|到手价|促销|日元|円|%|off(?![a-z0-9])|返现|赠品|预算|受賞|[nN]o\. *1|销量|最新|参数|认证|合规|日期|条款|核实|核对|卖点|规格|兼容')
    named=project or has(r'项目|跨渠道|gtm|全渠道|上市|活动|周报|复盘|正式|营销方案|整体规划')
    sensitive=sensitive or has(r'订单|电话|客户名单|私信|群聊|密钥|密码|用户明细')
    if continuation: out['review'].append('resume_scope')
    if named or commercial: out['review'].append('source_and_scope')
    if external: out['review'].append('external_action')
    if sensitive: out['review'].append('private_data')
    if out['review']: out['tier']='project'
    if continuation:
        out['module']='resolve_previous_project'
        return out
    if has(r'vike(?![a-z0-9])|gorey(?![a-z0-9])|voralight(?![a-z0-9])|shopify|独立站'):
        out.update(entry='commerce-ops',module='store_review',tier='project')
        return out
    for alias, rule in sorted(policy['legacy_aliases'].items(),key=lambda i:len(i[0]),reverse=True):
        if alias.lower() in q:
            out.update(entry=rule['primary_entry'].lstrip('$'),module=rule['default_mode'])
            return out
    check=has(r'审核|审稿|审阅|审一下|初稿|二审|二稿|复核|校对|有哪些问题|怎么改|反馈|检查')
    produce=has(r'改出|改完|新版本|生成|重做|交付|新版|重排')
    if has(r'邮件|edm|メルマガ|newsletter|件名|邮件标题'):
        out.update(entry='switchbot-japan-edm',module='switchbot-jp-edm-review' if check and not produce else 'production')
    elif has(r'博主|kol(?![a-z0-9])|媒体稿|作者|博文|ブログ|インフルエンサー'):
        out.update(entry='switchbot-japan-campaign',module='switchbot-jp-kol-review' if check else 'partnership')
    elif has(r'评价|口碑|voc(?![a-z0-9])|追评|评论|差评|用户反馈|竞品|关键词|市场调研|选品'):
        out.update(entry='jp-commerce-insights',module='jp-product-review-tracker' if has(r'评价|口碑|voc(?![a-z0-9])|追评|评论|差评|用户反馈') else 'research')
    elif has(r'amazon|日亚|a\+|ebc|gallery|listing|商品图|商品页'):
        out.update(entry='jp-commerce-content-flow',module='amazon-generic-mobile-preview' if has('预览|换图|手机端') else 'content')
    elif named or has(r'line(?![a-z0-9])|sns|app push|短链|utm|广告'):
        out.update(entry='switchbot-japan-campaign',module='campaign')
    if out['tier']!='project' and not check and not produce and not has(r'https?://|附件|文件|表格|html|文档|素材|视频|截图|图片|原稿|网页|查找|搜索|调研|抓取') and has('翻译|润色|缩短|压缩|改成日语|改一句|改这句|只改标题'):
        out.update(tier='quick',module='copy_only')
    if out['tier']=='specialist' and not out['entry']:
        out['module']='classify_scope'
    return out

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('request',help='脱敏任务描述，不传入原始私密内容')
    p.add_argument('--project',action='store_true')
    p.add_argument('--sensitive',action='store_true')
    print(json.dumps(route(**vars(p.parse_args())),ensure_ascii=False))
