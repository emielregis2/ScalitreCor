import codecs,hashlib,json,tempfile,unittest
from pathlib import Path
import korekta_llm as K
sha=lambda b:hashlib.sha256(b).hexdigest()

def create_doc(root,name,encoding="utf-8"):
    en=('Caf\u00e9.\\nSecond line.\\n'+'Filler sentence.\\n'*80).replace('\\n','\n').encode('cp1252')
    pl=('Zwykly tekst.\\nWadliwy tekst.\\n'+'Zdanie testowe.\\n'*80).replace('\\n','\n').encode(encoding)
    (root/(name+'.txt')).write_bytes(en);(root/(name+' pl.txt')).write_bytes(pl)
    def finding(n):return {'id':str(n),'status':'POTWIERDZONY','detektor':'test','typ':'test','dzialanie':'POPRAWKA_LLM'}
    def job(n):return {'linia_pl':n,'linie_en':[n],'wyniki':[str(n)],'dzialania':['POPRAWKA_LLM'],'slow_pl':2}
    d={'pliki':{'en':{'sciezka':name+'.txt','sha256':sha(en),'kodowanie':'cp1252'},'pl':{'sciezka':name+' pl.txt','sha256':sha(pl),'kodowanie':encoding}},
       'kwalifikacja_llm':'KANDYDAT_DO_WERYFIKACJI','podsumowanie':{'slow_pl':164},'wyniki':[finding(1),finding(2)],'zadania_llm':[job(1),job(2)]}
    return d,en,pl
def setup_report(root,docs,rows):
    data={'program':K.SIGNATURE,'format':'1.0','stan':'DIAGNOSTYKA_ZAKONCZONA','podsumowanie':{'slow_pl':164*len(docs)},'dokumenty':docs}
    raw=json.dumps(data).encode();(root/K.REPORT).write_bytes(raw)
    (root/'raport_korekty_llm_20000101-000000-000000.json').write_text(json.dumps({'program':'ScalitreCor.KOREKTA','status':'PRE_RELEASE_PARTIAL','diagnostic_sha256':sha(raw),'documents':rows}),encoding='utf-8')
def get_report(p):return json.loads(sorted((p/'org').glob('raport_korekty_llm.json'))[-1].read_bytes())
class Test(unittest.TestCase):
    def test_roundtrip(self):
        for codec,bom in [('utf-8',b''),('utf-8-sig',codecs.BOM_UTF8),('cp1250',b''),('cp1252',b''),('utf-16-le',codecs.BOM_UTF16_LE),('utf-16-be',codecs.BOM_UTF16_BE),('utf-32-le',codecs.BOM_UTF32_LE)]:
            form='Caf\u00e9.\r\nTest.\r\n' if codec!='cp1250' else 'Za\u017c\u00f3\u0142\u0107.\r\nTest.\r\n'
            enc='utf-8' if codec=='utf-8-sig' else codec
            raw=bom+form.encode(enc)
            self.assertEqual(K.encode_lines(K.text_lines(raw,codec),raw,codec)[0],raw)
        self.assertEqual(K.text_lines(b'Caf\xe9','cp1252'),['Caf\u00e9'])
        with self.assertRaises(ValueError):K.text_lines(b'\xff','utf-8 z bledami')
        converted,enc=K.encode_lines(['Test \u0105'],b'Test','cp1252')
        self.assertEqual(enc,'utf-8-sig');self.assertEqual(converted.decode('utf-8-sig'),'Test \u0105')
    def test_retry_only_failed_line(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);d,a,b=create_doc(p,'A','cp1250');e,_,_=create_doc(p,'B')
            setup_report(p,[d,e],[{'file':'A pl.txt','status':'RETRY','failed_details':[{'line':2,'code':'OUTPUT_TRUNCATED'}]},{'file':'B pl.txt','status':'CORE_PRE_RELEASE'}])
            active=[]
            def engine(items):
                active.extend(x['id'] for x in items if x['aktywny'])
                return {x['id']:('Poprawny tekst.' if x['aktywny'] else x['pl']) for x in items},[],[],{}
            self.assertEqual(K.run(p,'fake',retry_only=True,engine=engine),0)
            self.assertEqual(active,['2']);self.assertEqual((p/'A.txt').read_bytes(),a);self.assertEqual((p/'A pl.txt').read_bytes(),b)
            self.assertEqual((p/'core/A pl_core.txt').read_bytes(),b.replace(b'Wadliwy',b'Poprawny'))
            self.assertFalse((p/'core/B pl_core.txt').exists())
            r=get_report(p);self.assertEqual(r['summary']['changes'],1);self.assertTrue(r['retry_only'])
    def test_retry_partial_preserves_existing(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);d,a,b=create_doc(p,'A');(p/'core').mkdir()
            core=p/'core/A pl_core.txt';before=b.replace(b'Zwykly',b'Lepszy');core.write_bytes(before)
            setup_report(p,[d],[{'file':'A pl.txt','status':'REVIEW','output':core.name,'output_sha256':sha(before),'failed_details':[{'line':2,'code':'MULTIPLE_JSON_VALUES'}]}])
            def engine(items):
                assert [x['id'] for x in items if x['aktywny']]==['2']
                return {x['id']:('Poprawny tekst.' if x['aktywny'] else x['pl']) for x in items},[],[],{}
            self.assertEqual(K.run(p,'fake',retry_only=True,engine=engine),0)
            self.assertEqual(core.read_bytes(),before)
            outputs=list((p/'core').glob('*ponowienie*'))
            self.assertEqual(len(outputs),1);self.assertEqual(outputs[0].read_bytes(),before.replace(b'Wadliwy',b'Poprawny'))
    def test_old_encoding_error_recovered(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);d,a,b=create_doc(p,'A')
            setup_report(p,[d],[{'file':'A pl.txt','status':'SKIPPED','reason':'INVALID_OR_STALE_PAIR','error':"'utf-8' codec can't decode byte"}])
            seen=[]
            def engine(items):
                seen.extend(x['id'] for x in items if x['aktywny'])
                return {x['id']:x['pl'] for x in items},[],[],{}
            self.assertEqual(K.run(p,'fake',retry_only=True,engine=engine),0)
            self.assertEqual(seen,['1','2']);self.assertEqual((p/'A.txt').read_bytes(),a)
    def test_summary(self):
        x=K.result_summary([{'status':'SKIPPED','reason':'ENCODING_INVALID'},{'status':'RETRY','failed_tasks':1,'failed_details':[{'line':2,'code':'OUTPUT_TRUNCATED'}]}])
        self.assertEqual((x['blocked'],x['failed']),(1,1))
        self.assertIn('OUTPUT_TRUNCATED',x['reasons'])
    def test_final_format_failure_stops_retry_and_keeps_translation(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);d,a,b=create_doc(p,'A');setup_report(p,[d],[{'file':'A pl.txt','status':'RETRY','failed_details':[{'line':2,'code':'MULTIPLE_JSON_VALUES'}]}])
            calls=[]
            def engine(items):
                calls.extend(x['id'] for x in items if x['aktywny'])
                return {x['id']:x['pl'] for x in items},[],[{'id':'2','powod':'Invalid response','terminal':True}],{}
            self.assertEqual(K.run(p,'fake',retry_only=True,engine=engine,publish=True),2)
            self.assertEqual(calls,['2'])
            r=get_report(p);self.assertEqual(r['summary']['terminal'],1);self.assertEqual(r['summary']['retry_docs'],0)
            self.assertEqual(r['documents'][0]['status'],'RETRY_EXHAUSTED')
            self.assertEqual(K.run(p,'fake',retry_only=True,engine=engine,publish=True),2)
            self.assertEqual(K.run(p,'fake',engine=engine,publish=True),2)
            self.assertEqual(calls,['2']);self.assertEqual((p/'A pl.txt').read_bytes(),b);self.assertEqual((p/'A.txt').read_bytes(),a)
            self.assertFalse(list((p/'core').glob('*.txt')))
            self.assertEqual(get_report(p)['summary']['terminal'],1)
if __name__=='__main__':unittest.main(verbosity=2)
