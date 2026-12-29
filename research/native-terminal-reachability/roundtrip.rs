// SPDX-License-Identifier: GPL-2.0-only
// Read-only observed native Prepare/Forget roundtrip through #76 codec.
// No synthesized producer or decision semantics. Pipe data only.
use native_lfs_wire::{ActionHeader,Geometry,RecordHeader,RECORD_HEADER};
use std::io::{self,Read,Write};
fn main(){
    let mut input=Vec::new();io::stdin().read_to_end(&mut input).unwrap();
    assert!(input.len()<64*1024);
    let g=Geometry::new(2*1024*1024).unwrap();let mut offset=0;
    let mut forget=0;let mut prepare=0;
    let mut out=io::BufWriter::new(io::stdout().lock());
    while offset<input.len(){
        let n=u32::from_le_bytes(input[offset..offset+4].try_into().unwrap()) as usize;
        let b=&input[offset+4..offset+4+n];
        let h=RecordHeader::decode(b,g).unwrap();
        assert_eq!(h.client_len as usize,n-RECORD_HEADER);
        assert!(h.client_sequence==0&&h.client_index==0&&h.record_type==1&&h.transaction==24&&h.flags==0);
        let payload=&b[RECORD_HEADER..];let a=ActionHeader::decode(payload).unwrap();
        match a.redo {
            27=>{assert!(n==88&&a.undo==1&&a.redo_len==0&&a.undo_len==0&&
                a.redo_offset==40&&a.undo_offset==40&&a.target_attr==24&&a.lcn_count==0&&
                a.target_blocks==2&&a.target_vcn==0&&h.undo_next==0&&h.prev!=0);forget+=1;}
            19=>{assert!(n==208&&a.undo==19&&a.redo_len==56&&a.undo_len==56&&
                a.redo_offset==48&&a.undo_offset==104&&a.target_attr==24&&a.lcn_count==2&&
                a.target_blocks==2);prepare+=1;}
            _=>panic!("only observed Prepare/Forget"),
        }
        let lcns:Vec<i64>=(0..a.lcn_count as usize).map(|i|a.lcn(payload,i).unwrap()).collect();
        let mut candidate=b.to_vec();
        // Preserve opaque bytes, never choose convenient unknown padding.
        h.encode(&mut candidate[..RECORD_HEADER],g).unwrap();
        a.encode(&mut candidate[RECORD_HEADER..],&lcns,a.redo_bytes(payload).unwrap(),a.undo_bytes(payload).unwrap()).unwrap();
        assert_eq!(candidate,b);
        out.write_all(&(n as u32).to_le_bytes()).unwrap();
        out.write_all(&candidate).unwrap();offset+=4+n;
    }
    assert_eq!((forget,prepare),(104,7));out.flush().unwrap();
}
