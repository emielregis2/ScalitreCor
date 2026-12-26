"""Test częściowego zapisu w korekta_llm 8b. Sztuczne zdania, prawdziwy silnik 2.4, fałszywy model. Bez sieci i korpusu.

  python test_czesciowy_zapis.py [KATALOG_PROGRAM]   # domyślnie katalog z tym plikiem; musi zawierać korekta_llm.py i korekta/"""
import hashlib, importlib, io, json, sys, tempfile, unittest, urllib.request
from pathlib import Path
PROG = Path(sys.argv.pop(1) if len(sys.argv) > 1 else Path(__file__).resolve().parent).resolve(); sys.path.insert(0, str(PROG))
import korekta_llm as K
from korekta import autonom as A, szybka as S
sha = lambda b: hashlib.sha256(b).hexdigest()
EN = ["She closed the gate.", "He leaned against the wall.", "The night was quiet.", "She rubbed her eyes.", "He left the door open.", "The dog slept."]
PL = ["Zamknęła bramę.", "Oprzeł się o ścianę.", "Noc była cicha.", "Tarła oczy.", "Zostawił drzwi otwarty.", "Pies spał."]
DWA = '[]\n\nCzekaj, jednak: [["4","Tarła","Przetarła","Z"]]'

class Model(A.Klient):
    zle, awaria = {}, None
    def __init__(s, url, dziennik=None, timeout=300): super().__init__(url, dziennik)
    def pytaj(s, m, sy, d, l):
        if "do_korekty" in d:
            X = d["do_korekty"]; r = next((Model.zle[x["pl"]] for x in X if x["pl"] in Model.zle), None)   # zła odpowiedź psuje całą paczkę, silnik ją dzieli
            if isinstance(r, Exception): raise r
            if r is not None: return r
            return json.dumps([[x["id"], a, b, t] for x in X for a, b, t in (("Oprzeł", "Oparł", "F"), ("otwarty", "otwarte", "F")) if a in x["pl"]])
        if "pary" in d: return json.dumps([{"id": p["id"], **{v: "BLAD" if "Oprzeł" in p[v] or "otwarty" in p[v] else "OK" for v in ("wariant_1", "wariant_2")}} for p in d["pary"]])
        raise AssertionError("nieoczekiwane pytanie")

class Zapis(unittest.TestCase):
    def setUp(s):
        s.t = tempfile.TemporaryDirectory(); s.f = Path(s.t.name); (s.f / "org").mkdir(); tlo = "Zwykłe zdanie w tekście bez błędu. " * 40
        a = "\r\n".join(EN + ["Filler."] * 3).encode(); s.b = b"\xef\xbb\xbf" + "\r\n".join(PL + [tlo] * 3).encode(); (s.f / "org/A.txt").write_bytes(a); (s.f / "A pl.txt").write_bytes(s.b); s.a = a
        n = len(s.b.decode("utf-8-sig").split())
        doc = {"nazwa": "A pl.txt", "kwalifikacja_llm": "KANDYDAT_DO_WERYFIKACJI", "pliki": {"en": {"sciezka": "org/A.txt", "sha256": sha(a)}, "pl": {"sciezka": "A pl.txt", "sha256": sha(s.b)}}, "podsumowanie": {"slow_pl": n},
               "wyniki": [{"id": "w", "detektor": "fleksja", "typ": "t", "dzialanie": "POPRAWKA_LLM", "status": "POTWIERDZONY"}], "zadania_llm": [{"linia_pl": i, "linie_en": [i], "wyniki": ["w"], "dzialania": ["POPRAWKA_LLM"], "slow_pl": len(PL[i - 1].split())} for i in (2, 4, 5)]}
        (s.f / K.REPORT).write_text(json.dumps({"program": K.SIGNATURE, "format": "1.0", "stan": "DIAGNOSTYKA_ZAKONCZONA", "podsumowanie": {"slow_pl": n}, "dokumenty": [doc], "brakujace_pary": []}), encoding="utf-8")
        s.ensure=K.llm_runtime.ensure_model; K.llm_runtime.ensure_model=lambda *a,**k:(True,"fake"); s.k, s.o = A.Klient, urllib.request.build_opener; A.Klient = Model; Model.zle = {}
        class O:
            def open(self, *a, **k): return io.BytesIO(b'{"data":[{"id":"m"}]}')
        urllib.request.build_opener = lambda *a: O()
    def tearDown(s):
        s.assertEqual((s.f / "A pl.txt").read_bytes(), s.b); s.assertEqual((s.f / "org/A.txt").read_bytes(), s.a)
        A.Klient, urllib.request.build_opener = s.k, s.o; K.llm_runtime.ensure_model=s.ensure; s.t.cleanup()
    def biegnij(s):
        kod = K.run(s.f, "m", 5, 2, audit=True); p = sorted((s.f/"org").glob("raport_korekty_llm.json"))[-1].read_text(encoding="utf-8"); return kod, json.loads(p), p
    def core(s): p = s.f / "core/A pl_core.txt"; return p.read_bytes() if p.exists() else None
    def csvy(s): return [p.read_text(encoding="utf-8-sig") for p in (s.f/"org").glob("ocena_*.csv")]
    def test_bez_bledow(s):
        kod, r, _ = s.biegnij(); s.assertEqual((kod, r["documents"][0]["status"], r["documents"][0]["changes"]), (0, "CORE_PRE_RELEASE", 2)); s.assertEqual(s.core(), s.b.replace("Oprzeł".encode(), "Oparł".encode()).replace(b"otwarty", b"otwarte"))
    def test_nieudane_zadanie_nie_kasuje_innych_zmian(s):
        Model.zle = {PL[3]: DWA}; kod, r, tekst = s.biegnij(); d = r["documents"][0]
        s.assertEqual((kod, d["status"], d["changes"], d["failed_tasks"], r["failed_tasks"]), (2, "REVIEW", 2, 1, 1)); s.assertEqual(d["failed_details"], [{"line": 4, "code": "MULTIPLE_JSON_VALUES", "words": 2}])
        s.assertEqual(s.core(), s.b.replace("Oprzeł".encode(), "Oparł".encode()).replace(b"otwarty", b"otwarte")); s.assertEqual(s.csvy()[0].count("\n"), 3); s.assertFalse(any(x in tekst for x in ("Tarła", "Oparł", "otwarte", "Czekaj")))
    def test_bledna_linia_ma_zostac_bez_zmian(s):
        Model.zle = {PL[1]: ValueError("odpowiedź ucięta")}; _, r, _ = s.biegnij(); s.assertEqual(r["documents"][0]["failed_details"][0]["code"], "OUTPUT_TRUNCATED"); s.assertIn("Oprzeł".encode(), s.core()); s.assertIn(b"otwarte", s.core())
    def test_same_bledy_bez_core_i_mozna_powtorzyc(s):
        Model.zle = {p: DWA for p in PL}; kod, r, _ = s.biegnij(); s.assertEqual((kod, r["documents"][0]["status"]), (2, "RETRY")); s.assertIsNone(s.core()); s.assertEqual(s.csvy(), [])
        Model.zle = {}; kod, r, _ = s.biegnij(); s.assertEqual((kod, r["documents"][0]["changes"]), (0, 2)); s.assertIsNotNone(s.core())
    def test_zerwane_polaczenie_nadal_blokuje(s):
        Model.zle = {PL[4]: ConnectionResetError("x")}; kod, r, _ = s.biegnij(); s.assertEqual((kod, r["documents"][0]["status"]), (2, "ERROR")); s.assertIsNone(s.core()); s.assertEqual(s.csvy(), [])
    def test_zmiana_w_nieudanej_linii_blokuje(s):
        org = S.koryguj
        def zly(*a, **k): t, dz, z, p = org(*a, **k); return t, dz, [{"id": "2", "powod": "x"}], p
        S.koryguj = zly
        try: _, r, _ = s.biegnij()
        finally: S.koryguj = org
        s.assertEqual((r["documents"][0]["status"], r["documents"][0]["reason"]), ("ERROR", "Failed task modified its line")); s.assertIsNone(s.core())
    def test_kod_nie_przepuszcza_tekstu(s): s.assertEqual(K.failure_code("sekretny cytat z dokumentu"), "OTHER_FORMAT_ERROR")

if __name__ == "__main__": unittest.main(verbosity=1)
