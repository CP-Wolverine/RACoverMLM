"""Check the two hand-written witnesses of the necessity proposition and its minimal-witness remark with the oracle."""
import sys, os; sys.path.insert(0, os.path.dirname(__file__))
from oracle import Instance
# Remark 1: winner-based preemption violates justification / deny safety
I = Instance(["l0","l1","l2"], {"A":"l0","B":"l0","C":"l0","D":"l1","G":"l1","x":"l2"},
             {"D":"C","G":"B","x":"G"}, {("B","A"),("B","C"),("G","D")},
             {"d":("deny","B","A","a"),"g1":("grant","D","D","a"),"g2":("grant","A","x","a")})
I.app_sat = {(p,"x","x","a") for p in I.decls}; I.closure()
r=("x","x","a")
print("Remark1 effective:", I.evaluate(r)[0], sorted(I.evaluate(r)[3]), "| winner-based:", I.evaluate(r,"winner")[0], sorted(I.evaluate(r,"winner")[3]))
# Prop 1(i), derived levels: nearest-level grants although a narrower deny applies
J = Instance(["l0","l1"], {"S":"l0","T":"l0","U":"l0","x":"l1","y":"l1"}, {"x":"S","y":"U"}, {("U","T")},
             {"d":("deny","S","U","a"),"g":("grant","x","T","a")})
J.app_sat = {(p,"x","y","a") for p in J.decls}; J.closure()
r2=("x","y","a"); ann={p:J.dlevel(p) for p in J.decls}
print("Prop1(i) ours:", J.evaluate(r2)[0], sorted(J.evaluate(r2)[3]), "| nearest-level (derived):", J.evaluate_levels(r2, ann), "| levels", ann)
