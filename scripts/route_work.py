"""Recommend an owner and a next step. No writes, dispatch or publication."""
import argparse
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
POLICY = ROOT / 'operator/task-routing.yaml'
INSIGHTS = 'jp-commerce-insights'
CONTENT = 'jp-commerce-content-flow'
CAMPAIGN = 'switchbot-japan-campaign'
EDM = 'switchbot-japan-edm'


def route(request, *, project=False, sensitive=False):
    q = request.strip().casefold()
    if not q:
        raise ValueError('任务不能为空')
    policy = yaml.safe_load(POLICY.read_text(encoding="utf8"))
    out = dict(tier='specialist', entry=None, module=None, review=[], support=[],
               can_write=False, can_publish=False)

    def has(pattern, text=q):
        return bool(re.search(pattern, text))

    def choose(entry, module, *support):
        out.update(entry=entry, module=module, support=list(support))
        return out

    # Check the full request even when the task is a continuation or a legacy alias.
    continuation = has(r'继续|下一步|上次|接着|resume|沿用旧')
    external = has(r'发送|发布|上传|发给|写回|上线|同步到|覆盖|删除|发出|提交|更新到|回填到|上架|权限|寄样|投放|配信|publish|send|deploy')
    commercial = has(r'优惠|价格|折扣|报价|到手价|促销|日元|円|%|off(?![a-z0-9])|返现|赠品|预算|受賞|no\. *1|销量|最新|参数|认证|合规|日期|条款|核实|核对|卖点|规格|兼容|联网|查证')
    named = project or has(r'项目|跨渠道|gtm|全渠道|上市|活动|周报|复盘|正式|营销方案|整体规划')
    sensitive = sensitive or has(r'订单|电话|客户名单|私信|群聊|密钥|密码|用户明细')
    if continuation:
        out['review'].append('resume_scope')
    if named or commercial:
        out['review'].append('source_and_scope')
    if external:
        out['review'].append('external_action')
    if sensitive:
        out['review'].append('private_data')
    if out['review']:
        out['tier'] = 'project'
    if continuation:
        return choose(None, 'resolve_previous_project')

    # References and exclusions are context, not additional deliverables.
    target = re.sub(r'(?:不要|不做|不改|无需|不用|别再|不需要)[^，。；,;\n]*', '', q)
    target = re.sub(r'参考[^，。；,;\n]*?(?=设计|重写|制作|写给|生成|[，。；,;\n]|$)', '', target)
    check = has(r'审核|审稿|审阅|审一下|只审|先审|初稿|二审|二稿|复核|核对|校对|有哪些问题|怎么改|反馈|检查', target)
    revise = has(r'改出|改完|新版本|生成|重做|交付|新版|重排|再改|后改|直接改|回填|重写|重制', target)
    alias = next((rule for name, rule in sorted(policy['legacy_aliases'].items(),
                  key=lambda pair: -len(pair[0]))
                  if has(r'(?<![a-z0-9_-])' + re.escape(name.casefold()) + r'(?![a-z0-9_-])', target)), None)
    if alias:
        entry = alias['primary_entry'].lstrip('$')
        if entry == EDM and (check or revise):
            return choose(EDM, 'production' if revise else 'switchbot-jp-edm-review')
        return choose(entry, alias['default_mode'])

    shop = has(r'shopify|独立站|店铺预览|官网改版|网站验收', target)
    brand = has(r'(?<![a-z0-9])(?:vike|gorey|voralight)(?![a-z0-9])', target)
    artwork = has(r'海报|banner|\bkv\b|视觉稿|裁切|裁剪|裁图|改图|配图|出图|素材图', target)
    page = has(r'日亚|amazon|listing|gallery|a\+|ebc|商品图|商品页', target)
    mail = has(r'edm|メルマガ|newsletter|件名|群发|订阅用户', target)
    social = has(r'(?<![a-z0-9])(?:line|sns)(?![a-z0-9])|app *push', target)
    partner = has(r'博主|kol(?![a-z0-9])|媒体|作者|博文|ブログ|インフルエンサー|合作方|代理商|供应商', target)
    reviews = has(r'评价|口碑|voc(?![a-z0-9])|追评|评论|差评|用户反馈', target)
    preview = has(r'预览|换图|手机端', target)
    page_work = has(r'构图|重写|改写|商品图|卖点图|主图|制作|生成|设计|创作|改版|文案|排版|(?:做|改|写|更新).{0,8}(?:商品页|listing|gallery|a\+|ebc)', target)

    if (not out['review'] and not check and not revise and not shop and not brand
            and not has(r'https?://|附件|文件|表格|html|文档|素材|视频|截图|图片|原稿|网页|查找|搜索|调研|抓取|生成')
            and has('翻译|润色|缩短|压缩|改成日语|改一句|改这句|只改标题')):
        out['tier'] = 'quick'
        return choose(EDM if mail else CAMPAIGN if partner else None, 'copy_only')

    # One campaign owns coordinated outputs. A link or reference in one message is not another channel.
    channels = sum((mail, social, page, shop))
    joint = has(r'跨渠道|全渠道|多渠道|各渠道|同时|联动|一起|复盘|统筹|同步改|统一改|渠道计划', target)
    mail_links = mail and has(r'(?:放|加|附|指向|里|检查|核对).{0,24}(?:链接|网址|url)', target)
    combined = social and has('、|和|以及|及|与|[+]', target)
    if channels > 1 and (joint or (combined and not mail_links)):
        out['tier'] = 'project'
        return choose(CAMPAIGN, 'campaign')

    site_work = has(r'改版|回填|更新到|验收|主题|店铺预览|上架|上线|发布|上传|搭建|换图|替换|换 *banner|导航|装修|改网站|改首页', target)
    if (shop or brand) and (site_work or not (artwork or mail or partner)):
        out['tier'] = 'project'
        return choose('commerce-ops', 'store_review')

    if partner and not mail and not (page and page_work and reviews):
        judge = check or has('审博主|判断|异议|是否补拍|要不要补拍|修改意见', target)
        return choose(CAMPAIGN, 'switchbot-jp-kol-review' if judge else 'partnership')
    if mail or has('邮件', target):
        return choose(EDM, 'switchbot-jp-edm-review' if check and not revise else 'production')
    if page and (page_work or (preview and not reviews)):
        if preview and not page_work:
            return choose(CONTENT, 'amazon-generic-mobile-preview')
        if reviews:
            reuse = has('同一?批|上批|现有|已有|不再抓|别重|不要再抓|用这批|已提供|禁止抓|不抓')
            return choose(CONTENT, 'content', 'reuse_evidence' if reuse else 'jp-product-review-tracker')
        return choose(CONTENT, 'content')
    if reviews or has('竞品|关键词|市场调研|选品', target):
        return choose(INSIGHTS, 'jp-product-review-tracker' if reviews else 'research')
    if page:
        return choose(CONTENT, 'content')
    if artwork:
        return choose(CAMPAIGN, 'visual-system')
    if named or social or has('短链|utm|广告', target):
        return choose(CAMPAIGN, 'campaign')
    return choose(None, 'classify_scope')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('request', help='脱敏任务描述，不传入原始私密内容')
    parser.add_argument('--project', action='store_true')
    parser.add_argument('--sensitive', action='store_true')
    print(json.dumps(route(**vars(parser.parse_args())), ensure_ascii=False))
