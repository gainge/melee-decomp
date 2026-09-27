"""Paired input/gameplay payload checks for the distinct pause fixture."""
import struct
from audit_gdb_inputs import require
from audit_route_aligned_v1 import validate_object

def paired_rows(result,pairs):
    starts=[i for i,(q,v) in enumerate(pairs) if q=='m801a4de8,4']
    rows=result['samples'];require(len(starts)==len(rows),'Sample/outer-stop count')
    require(sum(q=='s' for q,v in pairs)==(5*len(rows)-1 if result.get('advance_mode')=='Step' else 0),'Step workload differs')
    for index,(start,row) in enumerate(zip(starts,rows)):
        chunk=pairs[start:starts[index+1] if index+1<len(starts) else len(pairs)]
        values={}
        for q,v in chunk:values.setdefault(q,[]).append(v)
        def reads(q):return values.get(q,[])
        for address,word in [('801a4de8','4be74af9'),('80377538','881e0003'),('80377584','3b7e0028'),('801a4dec','800d9368'),('801a4ff0','481d924d')]:
            require(reads('m'+address+',4')==[word],'Breakpoint instruction identity')
        require(reads('m80479d58,c')==[row['before'],row['finish']],'Counter evidence mismatch')
        require(reads('m804c1f78,34')==[row['pad_lib']]*2,'Queue freeze evidence mismatch')
        require(reads('m'+row['selected_address']+',30')==[row['raw']]*2,'Raw entry evidence mismatch')
        for q,key in [('m804c1f78,c','consumed_lib'),('m804c1fac,110','master'),('m804c21cc,110','game'),('p19','selected_register'),('p41','msr')]:
            require(reads(q)==[row[key].lower()],'Payload evidence mismatch: '+key)
        require(reads('m80479d30,6')==[row['route']]*2,'Route evidence mismatch')
        pointers=reads('m804d5f94,4');require(pointers and len(set(pointers))==1,'RNG pointer changed')
        expected=[row['rng_before'],row['rng']] if 'rng_before' in row else [row['rng']]
        require(reads('m'+pointers[0]+',4')==expected,'RNG evidence mismatch')
        lib=bytes.fromhex(row['pad_lib']);after=bytes.fromhex(row['consumed_lib']);raw=bytes.fromhex(row['raw'])
        n,r,count=lib[0],lib[1],lib[3];pointer=int.from_bytes(lib[8:12],'big')
        require(0<n and r<n and 0<count<=n and pointer%4==0 and 0x80000000<=pointer and pointer+n*48<=0x81800000,'Invalid queue bounds')
        require(int(row['selected_address'],16)==pointer+48*r==int(row['selected_register'],16),'Selected entry identity')
        require(after[1]==(r+1)%n and after[3]==count-1,'Not one consumed entry')
        require(int(row['msr'],16)&0x8000==0,'Interrupts enabled at capture')
        require(len(raw)==48 and len(bytes.fromhex(row['master']))==272 and len(bytes.fromhex(row['game']))==272,'Payload size')
        require(row['scene_before']==index and row['scene_after']==index+1,'Startup counter discontinuity')
        if result.get('connected_requested'):
            require(bytes.fromhex(row['master'])[0x41]==0 and bytes.fromhex(row['game'])[0x41]==0,'Conditioned controller error')
    starts = [i for i, (q, v) in enumerate(pairs) if q == 'm801a4de8,4']
    rows = result['samples']
    for i, (start, row) in enumerate(zip(starts, rows)):
        values = {}
        for q, v in pairs[start:starts[i+1] if i+1 < len(starts) else len(pairs)]:
            values.setdefault(q, []).append(v)
        g = row['gameplay']
        validate_object(g)
        expected = [('804c20bc', 272, row['copy']), ('80453080', 16, g['player']),
                    ('8049e750', 4, g['stage']), ('8049ed9a', 4, g['targets']),
                    ('8046b6a0', 48, g['match']), (g['entity_address'], 4, g['gobj_pointer']),
                    (g['gobj_pointer'], 56, g['gobj']), (g['fighter_pointer'], 16, g['fighter_header'])]
        address = int(g['fighter_pointer'], 16)
        for offset, size, key in [(16, 4, 'action'), (176, 12, 'position'), (128, 12, 'velocity'), (2196, 4, 'animation'), (1562, 1, 'controller')]:
            expected.append((format(address + offset, 'x'), size, g['fighter'][key]))
        for offset, size, key in [(0x2218, 16, 'flags'), (0x620, 80, 'input'), (0x219c, 4, 'input_callback')]:
            require(len(bytes.fromhex(g['control'][key])) == size, 'Control payload size')
            expected.append((format(address + offset, 'x'), size, g['control'][key]))
        for address, size, value in expected:
            require(values.get('m' + address + ',' + format(size, 'x')) == [value], 'Paired payload mismatch: ' + address)
        require(row['route'] == '0f0f01010000', 'Not calibrated Target Test gameplay')
        require(struct.unpack('>2I', bytes.fromhex(row['before'])[:8]) == (i,i), 'Before scene counter discontinuity')
        require(struct.unpack('>2I', bytes.fromhex(row['finish'])[:8]) == (i+1,i), 'Finish scene counter discontinuity')
    return len(rows)
