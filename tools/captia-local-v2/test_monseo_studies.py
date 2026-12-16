from captia_monseo import txt
import monseo_ab as ab
import sqlite3
import unittest
import monseo_studies as studies


class Studies(unittest.TestCase):
    def setUp(self):
        self.c = c = sqlite3.connect(":memory:")
        self.addCleanup(c.close)
        c.row_factory = sqlite3.Row
        c.executescript("""CREATE TABLE calendar(id,channel,task,slot,campaign);
        CREATE TABLE approvals(task,decision);
        CREATE TABLE outcomes(reservation,origin,metric,day,value);""" + studies.SCHEMA + ab.SCHEMA)
        for i in "1234":
            c.execute("INSERT INTO calendar VALUES (?,1,?,?,'film')",(i,i,"2025-01-01T0"+i+":00"))
            c.execute("INSERT INTO approvals VALUES (?,'approved')",(i,))
        self.data=dict(A=["1","2"],B=["3","4"],days=1,hypothesis="test",origin="test")

    def test_protocol(self):
        c=self.c
        studies.register(c,1,"p","2024-12-31",self.data,txt)
        protocol=dict(c.execute("SELECT * FROM studies").fetchone())
        with self.assertRaises(ValueError):
            studies.evaluate(c,protocol)
        for i in "1234":
            c.execute("INSERT INTO outcomes VALUES (?,'test','views','2025-01-01',?)",(i,int(i)))
        self.assertEqual(studies.evaluate(c,protocol)["difference"],2)
        c.execute("UPDATE approvals SET decision='rejected'")
        with self.assertRaises(ValueError):
            studies.evaluate(c,protocol)

    def test_late(self):
        with self.assertRaises(ValueError):
            studies.register(self.c,1,"p","2025-01-01",self.data,txt)

    def test_randomized(self):
        c=self.c
        result=ab.assign(c,1,"p","2024-12-31",dict(self.data,pairs=[["1","2"],["3","4"]]),txt,studies.register)
        self.assertEqual(sorted(result["A"]+result["B"]),list("1234"))
        for arm,value in [("A",10),("B",14)]:
            for i in result[arm]:
                c.execute("INSERT INTO outcomes VALUES (?,'test','views','2025-01-01',?)",(i,value))
        protocol=dict(c.execute("SELECT * FROM studies").fetchone())
        stats=ab.uncertainty(c,studies.evaluate(c,protocol))
        self.assertEqual(stats["permutation_p"],0.5)
        self.assertEqual(stats["difference"],4)
