import unittest
from korekta.deterministyczna import Dictionary,deterministic,safe_quote,safe_loop,safe_number

def rule(a,b,cls='A'):
    return dict(zle=a,dobrze=b,klasa=cls,tryb='auto',aktywna=True)
def finding(typ,det,n,lo,hi,**kw):
    return dict(id=str(n),typ=typ,detektor=det,status='POTWIERDZONY',pl=dict(linia=n,od=lo,do=hi),en=[dict(linia=n)],dowody=kw)
class Test(unittest.TestCase):
    def test_dictionary(self):
        D=Dictionary([rule('prubny','probny'),rule('poprawne','zle','B'),rule('aa','bb'),rule('bb','cc')])
        self.assertEqual(D.edits('Prubny poprawne aa'),[(0,6,'Probny','SLOWNIK_A')])
        self.assertFalse(D.edits('nieprubny'))
    def test_loop(self):
        self.assertEqual(safe_loop('dwa slowa, dwa slowa, dwa slowa, dwa slowa','Two words.',4),'dwa slowa')
        self.assertIsNone(safe_loop('dwa slowa, dwa slowa, dwa slowa, dwa slowa','Two words two words two words two words',4))
        self.assertIsNone(safe_loop('tak tak tak tak','Yes.',4))
    def test_quotes(self):
        self.assertEqual(safe_quote('\"Dzien dobry.','\"Good morning.\"'),(12,12,'\"','CUDZYSLOW_PELNA_WYPOWIEDZ'))
        self.assertIsNone(safe_quote('\"Dzien dobry. A potem poszedl.','\"Good morning,\" he said.'))
        self.assertIsNone(safe_quote('\"Dzien dobry.','The day was good.'))
    def test_number(self):
        self.assertEqual(safe_number('Bylo 12 osob.','There were 13 people.',5,7),'13')
        self.assertIsNone(safe_number('Bylo 12 km.','There were 13 miles.',5,7))
        self.assertIsNone(safe_number('Bylo 12 i 14 osob.','There were 13 people.',5,7))
    def test_preserve(self):
        t='wcisnij';f=finding('forma_nieistniejaca','fleksja',1,0,len(t))
        p=['wcisnij\r','Bez zmian.',''];o,e,r=deterministic({'wyniki':[f]},['Press.'],p,Dictionary([]))
        self.assertEqual(o,['wci\u015bnij\r','Bez zmian.',''])
        self.assertEqual(p,['wcisnij\r','Bez zmian.','']);self.assertEqual(len(e),1)
    def test_untranslated_block(self):
        p=['prubny'];f=finding('fragment_skopiowany_z_EN','nieprzetlumaczone',1,0,6)
        o,e,r=deterministic({'wyniki':[f]},['prubny'],p,Dictionary([rule('prubny','probny')]))
        self.assertEqual(o,p);self.assertFalse(e)
    def test_python_only_no_model_and_residual(self):
        import tempfile,json,hashlib
        from pathlib import Path
        from unittest.mock import patch
        import korekta_llm as K
        for residual in (False,True):
            with tempfile.TemporaryDirectory() as temp:
                root=Path(temp);a=b'Press.\n';b=b'wcisnij\n'
                (root/'A.txt').write_bytes(a);(root/'A pl.txt').write_bytes(b)
                fs={k:dict(sciezka=name,sha256=hashlib.sha256(raw).hexdigest()) for k,name,raw in [('en','A.txt',a),('pl','A pl.txt',b)]}
                d=dict(pliki=fs,kwalifikacja_llm='KANDYDAT_DO_WERYFIKACJI',podsumowanie={'slow_pl':1},wyniki=[],zadania_llm=[])
                (root/K.REPORT).write_text(json.dumps(dict(program=K.SIGNATURE,format='1.0',stan='DIAGNOSTYKA_ZAKONCZONA',podsumowanie={'slow_pl':1},dokumenty=[d])),encoding='utf-8')
                edits=[dict(line=1,type='PISOWNIA',start=0,old='wcisnij',new='wci\u015bnij')]
                jobs={1:dict(pl='wci\u015bnij',priority=0)} if residual else {}
                with patch.object(K,'prepare',return_value=(['wci\u015bnij',''],edits,jobs,0)),patch('urllib.request.build_opener',side_effect=AssertionError('no model')):
                    K.run(root,'no-model',limit=20,python_only=True)
                self.assertEqual((root/'A pl.txt').read_bytes(),b)
                self.assertEqual((root/'core/A pl_core.txt').exists(),not residual)
if __name__=='__main__':unittest.main(verbosity=2)
