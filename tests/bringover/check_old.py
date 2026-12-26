#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Reads the made-up profiles of make_old.py with app/dadsfam_meerkat/olddata.py: everything there, right to the letter,
only with the right primary password, and not one byte or time of the old profiles changed.
    python3 -I tests/bringover/check_old.py FOLDER"""
import hashlib,json,os,subprocess,sys,time
ROOT=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))));sys.dont_write_bytecode=True;sys.path[:0]=[ROOT+'/app',ROOT+'/tests/bringover']
from dadsfam_meerkat import olddata as o
import make_old as m
assert o.aes_cbc_decrypt(bytes.fromhex('603deb1015ca71be2b73aef0857d77811f352c073b6108d72d9810a30914dff4'),bytes(range(16)),bytes.fromhex('f58c4c04d6e5f1ba779eabfb5f7bfbd6')).hex()=='6bc1bee22e409f96e93d7e117393172a'
k=bytes(range(1,25));ct=subprocess.run(['openssl','enc','-des-ede3-cbc','-K',k.hex(),'-iv','0102030405060708'],input='made up ä'.encode(),capture_output=True,check=True).stdout
assert o._unpad(o.des3_cbc_decrypt(k,bytes(range(1,9)),ct),8).decode()=='made up ä'
def one(p): return (os.readlink(p) if os.path.islink(p) else hashlib.sha256(open(p,'rb').read()).hexdigest(), os.lstat(p).st_mtime_ns)
def sums(d): return {os.path.join(t,f): one(os.path.join(t,f)) for t,_,fs in os.walk(d) for f in fs}
want={(a,u):p for a,f,r,u,p in m.LOGINS if r is None}
for kind,pw in (('plain',''),('open',''),('primary',m.PRIMARY)):
    d=os.path.join(sys.argv[1],kind);b=sums(d);t=time.time()
    with o.Old(d) as x:
        print(kind,x.look(),f'{time.time()-t:.2f}s')
        if pw:
            for w in ('','wrong'):
                try: x.passwords(w); raise SystemExit('opened without the password')
                except o.NeedsPrimary as e: print('  ',e)
        got,win,bad=x.passwords(pw); assert {(g['url'],g['username']):g['password'] for g in got}==want and (win,bad)==(1,0),(got,win,bad)
        if kind=='plain': print(json.dumps(x.bookmarks(),ensure_ascii=False)); print(len(x.history()),x.history()[-1])
        tmp=x.tmp
    assert not os.path.exists(tmp) and sums(d)==b
print('ok')
