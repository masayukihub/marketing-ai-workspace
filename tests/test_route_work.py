import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from route_work import route
CASES=[
 ('润色这句日语','quick','copy_only'),
 ('EDM只改标题','quick','copy_only'),
 ('给博主的回复缩短一下','quick','copy_only'),
 ('把下面这句翻译成日文','quick','copy_only'),
 ('翻译促销条款','project','source_and_scope'),
 ('把报价发给博主','project','external_action'),
 ('帮我继续做 EDM','project','resolve_previous_project'),
 ('继续上次的选品','project','resolve_previous_project'),
 ('审核日本博主二稿','specialist','switchbot-jp-kol-review'),
 ('KOL初稿有哪里要改','specialist','switchbot-jp-kol-review'),
 ('KOL合作名单','specialist','partnership'),
 ('邮件二审','specialist','switchbot-jp-edm-review'),
 ('EDM审核后改出新版','specialist','production'),
 ('EDM发送前检查','project','switchbot-jp-edm-review'),
 ('日亚商品页手机端预览','specialist','amazon-generic-mobile-preview'),
 ('Amazon Listing 文案','specialist','content'),
 ('Amazon评价去重','specialist','jp-product-review-tracker'),
 ('竞品关键词研究','specialist','research'),
 ('shopify只改标题','project','store_review'),
 ('VORALIGHT商品数据','project','commerce-ops'),
 ('本周全渠道复盘','project','campaign'),
 ('新活动EDM折扣核对','project','source_and_scope'),
 ('客户名单翻译','project','private_data'),
 ('Amazon Listing Asset Capture','specialist','ASSET_CAPTURE'),
 ('查看这个附件并翻译','specialist','classify_scope'),
 ('把文案发布到SNS','project','external_action'),
 ('新产品营销方案','project','campaign'),
 ('博主回复润色后发出','project','external_action')]
class Routes(unittest.TestCase):
    def test_context_flags(self):
        self.assertEqual(route('翻译',project=True)['tier'],'project')
        self.assertEqual(route('翻译',sensitive=True)['tier'],'project')
    def test_empty(self):
        with self.assertRaises(ValueError): route(' ')
def case(text,tier,task):
    def run(self):
        r=route(text)
        self.assertEqual(r['tier'],tier,r)
        self.assertIn(task,[r['module'],r['entry'],*r['review']])
        self.assertFalse(r['can_write'] or r['can_publish'])
    return run
for i,row in enumerate(CASES):
    setattr(Routes,'test_route_%02d'%i,case(*row))


class DeliverableRouting(unittest.TestCase):
    """Test the destination itself, independently from the approval flags."""

    def test_owner_and_step(self):
        campaign = "switchbot-japan-campaign"
        edm = "switchbot-japan-edm"
        content = "jp-commerce-content-flow"
        insights = "jp-commerce-insights"
        for request, entry, module in [
            ("不要用 $switchbot-jp-edm-review，只做日亚商品页", content, "content"),
            ("只写一封 EDM，放 LINE 和日亚链接", edm, "production"),
            ("用已有评价更新日亚商品页", content, "content"),
            ("先审核 EDM 再生成 HTML", edm, "production"),
            ("先审后改这封 EDM", edm, "production"),
            ("EDM 和日亚商品页一起改", campaign, "campaign"),
            ("仅核对这封 EDM 里的 LINE 和日亚链接", edm, "switchbot-jp-edm-review"),
            ("参考上期 EDM 设计一张日亚主图", content, "content"),
            ("根据博主的评价重写日亚 A+ 文案", content, "content"),
            ("根据同一批评价写日亚商品页", content, "content"),
            ("只在日亚预览里修改第二张图", content, "amazon-generic-mobile-preview"),
            ("参考上一封邮件写给媒体的商务回复", campaign, "partnership"),
            ("统一改 EDM 和日亚的活动价格", campaign, "campaign"),
            ("同时改 EDM 和 LINE 的价格", campaign, "campaign"),
            ("只想给我的 EDM 里放日亚和官网链接", edm, "production"),
            ("只看 VIKE 海报怎么改", campaign, "visual-system"),
            ("官网 Banner 改好后更新到 Shopify", "commerce-ops", "store_review"),
            ("给日本博主写一封日语报价邮件", campaign, "partnership"),
            ("给媒体拟一封邀约邮件", campaign, "partnership"),
            ("博主不同意补拍，判断后写邮件回复", campaign, "switchbot-jp-kol-review"),
            ("已同意不用补拍，只回邮件给博主", campaign, "partnership"),
            ("给订阅用户写一期 Newsletter，介绍博主测评", edm, "production"),
            ("用博主评价做一封 EDM", edm, "production"),
            ("检查这封 EDM 的日亚商品页链接", edm, "switchbot-jp-edm-review"),
            ("用 $switchbot-jp-edm-review 审完后改出新版 HTML", edm, "production"),
            ("optimize-japan-edm 只复核 E02", edm, "switchbot-jp-edm-review"),
            ("先审 EDM 再改，交付新版", edm, "production"),
            ("只审这封 EDM，告诉我怎么改", edm, "switchbot-jp-edm-review"),
            ("新品活动要同时做 EDM、LINE 和日亚商品页", campaign, "campaign"),
            ("跨渠道活动复盘，比较 EDM、日亚和 SNS 的 ROI", campaign, "campaign"),
            ("会员活动 EDM 的标题和预览", edm, "production"),
            ("VIKE 只裁一张海报，不改网站", campaign, "visual-system"),
            ("品牌独立海报，只要改图", campaign, "visual-system"),
            ("为日亚商品页制作一张 Banner，参考 Shopify 的配色", content, "content"),
            ("Shopify 首页换 Banner 并检查手机端", "commerce-ops", "store_review"),
            ("只在店铺预览中替换首页图并验收", "commerce-ops", "store_review"),
            ("Shopify 商品页改版，参考日亚评价", "commerce-ops", "store_review"),
            ("查日本用户评价并做日亚商品页构图", content, "content"),
            ("根据现有 Amazon 差评摘要重写 A+ 文案", content, "content"),
            ("用现有评价做日亚商品页构图，不要再抓", content, "content"),
            ("只查日亚商品页的最新评论", insights, "jp-product-review-tracker"),
            ("提取商品页里的竞品关键词", insights, "research"),
            ("制作 Gallery 主图并看手机预览", content, "content"),
            ("已有图，日亚手机预览只替换第2张A+", content, "amazon-generic-mobile-preview"),
            ("Amazon Listing Asset Capture", insights, "ASSET_CAPTURE"),
        ]:
            with self.subTest(request=request):
                result = route(request)
                self.assertEqual((result["entry"], result["module"]), (entry, module), result)
                self.assertFalse(result["can_write"] or result["can_publish"])

    def test_explicit_boundaries(self):
        for request, flag in [
            ("继续上次的日亚商品页，把第二张图上传", "external_action"),
            ("给媒体写邮件并发送", "external_action"),
            ("给博主撰写报价邮件", "source_and_scope"),
            ("翻译并联网查证", "source_and_scope"),
            ("客户名单只翻译一句", "private_data"),
        ]:
            with self.subTest(request=request):
                result = route(request)
                self.assertEqual(result["tier"], "project")
                self.assertIn(flag, result["review"])
                self.assertFalse(result["can_write"] or result["can_publish"])
        self.assertEqual(route("根据同一批评价写日亚商品页")["support"], ["reuse_evidence"])
        self.assertEqual(route("上次的 K01 复核博主二稿")["module"], "resolve_previous_project")
        self.assertEqual(route("只写一封 EDM，不做 LINE 或 SNS")["module"], "production")
        self.assertEqual(route("用已有评价做日亚商品页，别重新抓")["support"], ["reuse_evidence"])
        self.assertEqual(route("先抓评价再做日亚商品页构图")["support"], ["jp-product-review-tracker"])
