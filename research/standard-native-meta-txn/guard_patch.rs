// SPDX-License-Identifier: GPL-2.0-only
// Compiled guard proof already covers every immutable real wire byte.
// This is the same old FILE reseal, restricted to the bound safe flag and
// USA tag/trailers. Replacement words never change for this mutable shape.
impl RawGuardProof {
    pub fn next_into(&self, seed:&[u8;GROUP], primary:&[u8;GROUP], mirror:&[u8;GROUP],
                     from_dirty:bool, out:&mut[u8;GROUP])->Result<()> {
        self.check(seed,primary,mirror,from_dirty)?;
        let old=self.tag(primary)?;
        let next=if old==u16::MAX-1{1}else{old+1};
        out.copy_from_slice(primary);
        w16(out,self.flag,u16::from(!from_dirty));
        w16(out,self.usa,next);
        for at in [3*RECORD+510,3*RECORD+1022]{w16(out,at,next);}
        self.check(seed,out,out,!from_dirty)
    }
}
