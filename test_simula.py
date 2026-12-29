import unittest
from simula import probar

class Simulador(unittest.TestCase):
    def setUp(self):
        self.param=(0,.005,10,15)
        self.fila=lambda t,p:(t,'A',p,10,10,1)
        self.datos=[self.fila(t,1) for t in range(3)]

    def test_costes(self):
        s,_,h=probar(self.datos+[self.fila(12,1),self.fila(13,1)],self.param)
        self.assertAlmostEqual(s,100-5-.01+5*(.9875*.995)**2)
        self.assertEqual(h[0][1:4],(1,2,13))

    def test_venta_demorada(self):
        s,_,h=probar(self.datos+[self.fila(3,1.2),self.fila(4,.8)],self.param)
        self.assertEqual(h[0][4],'objetivo')
        self.assertLess(s,100)

    def test_no_inventar_salida(self):
        s,_,h=probar(self.datos,self.param)
        self.assertEqual(h[0][4],'sin_cierre')
        self.assertAlmostEqual(s,94.995)

    def test_caducidad(self):
        self.assertEqual(probar(self.datos[:2]+[self.fila(9,1)],self.param)[0],100)
