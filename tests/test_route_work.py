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
