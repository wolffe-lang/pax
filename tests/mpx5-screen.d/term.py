#!/usr/bin/env python3
"""The measured VT rows held to screen-ref independently of the kernel."""
import pathlib
import runpy
import unittest
REF = runpy.run_path(str(pathlib.Path(__file__).resolve().parents[2] / 'tools/screen-ref'))
Term = REF['Term']
D = 1 << 24  # px226: a direct colour (the rows' own constants, not screen-ref's)
BLINK = 1 << 25
UL = 1 << 26  # px226: a cell's underline row

def term(data, cols=80, rows=25):
    t=Term(cols,rows)
    for b in data: t.feed(b)
    return t

class Cursor(unittest.TestCase):
    def test_cup_hvp(self):
        t=term(b'\33[3;5HX\33[4;7fY')
        self.assertEqual(t.cells[2][4],(88,7,0)); self.assertEqual(t.cells[3][6],(89,7,0))
        self.assertEqual((t.cy,t.cx),(3,7))
    def test_relative(self):
        t=term(b'\33[5;5H\33[2A\33[3C\33[B\33[DX')
        self.assertEqual(t.cells[3][6],(88,7,0)); self.assertEqual((t.cy,t.cx),(3,7))
    def test_hpa_vpa(self):
        t=term(b'\33[9G\33[4dX'); self.assertEqual(t.cells[3][8],(88,7,0))
    def test_defaults_and_clamps(self):
        t=term(b'\33[999;999HX\33[0;0HY')
        self.assertEqual(t.cells[-1][-1],(88,7,0)); self.assertEqual(t.cells[0][0],(89,7,0))
        self.assertEqual((t.cy,t.cx,t.wrap),(0,1,False))
    def test_negative_clamps(self):
        t=term(b'\33[999A\33[999DX'); self.assertEqual(t.cells[0][0],(88,7,0))
    def test_private_is_not_cup(self):
        t=term(b'\33[?5;5HX'); self.assertEqual(t.cells[0][0],(88,7,0))
    def test_parameter_capacity(self):
        for n in (8, 9, 15, 16):
            with self.subTest(n=n):
                t=term(('\33[3;4' + ';0'*(n-2) + 'HX').encode())
                self.assertEqual(t.cells[2][3],(88,7,0))
    def test_parameter_overflow_is_ignored(self):
        for n in (17, 18, 32):
            with self.subTest(n=n):
                t=term(('\33[3;4' + ';0'*(n-2) + 'HX').encode())
                self.assertEqual(t.cells[0][0],(88,7,0))

class Erase(unittest.TestCase):
    def test_ed(self):
        for mode,want in [(0,[(0,0,97)]),(1,[(0,2,99),(1,0,100),(1,1,101),(1,2,102)]),(2,[])]:
            t=term(b'abc\33[2;1Hdef\33[1;2H'+f'\33[{mode}J'.encode())
            got=[(y,x,c[0]) for y,row in enumerate(t.cells) for x,c in enumerate(row) if c[0]!=32]
            self.assertEqual(got,want); self.assertEqual((t.cy,t.cx),(0,1))
    def test_el(self):
        for mode,want in [(0,'ab   '),(1,'   de'),(2,'     ')]:
            t=term(b'abcde\33[1;3H'+f'\33[{mode}K'.encode())
            self.assertEqual(''.join(chr(c[0]) for c in t.cells[0][:5]),want)
            self.assertEqual((t.cy,t.cx),(0,2))
    def test_invalid_mode(self):
        t=term(b'abc\33[9J\33[9K'); self.assertEqual(t.cells[0][:3],[(97,7,0),(98,7,0),(99,7,0)])

class Rendition(unittest.TestCase):
    def test_reset_parts(self):
        t=term(b'\33[1mA\33[22mB\33[7mC\33[27mD')
        self.assertEqual(t.cells[0][:4],[(65,15,0),(66,7,0),(67,0,7),(68,7,0)])
    def test_bright_background(self):
        t=term(b'\33[101mA'); self.assertEqual(t.cells[0][0],(65,7,9))
    def test_indexed(self):
        # px226: exact, where the VT drew the nearest of its 16 (9, 2 and 7)
        t=term(b'\33[38;5;196mR\33[48;5;46mG\33[38;5;244mX')
        self.assertEqual(t.cells[0][:3],[(82,D|0xff0000,0),(71,D|0xff0000,D|0x00ff00),(88,D|0x808080,D|0x00ff00)])
    def test_palette(self):
        # px226: every index xterm's: 0-15 the palette's entry (a background
        # 8-15 bright), the cube's levels, the greys
        lv=[0,95,135,175,215,255]
        for bg in (False,True):
            for i in range(256):
                if i<16: want=i
                elif i<232: want=D|(lv[(i-16)//36]<<16)|(lv[(i-16)//6%6]<<8)|lv[(i-16)%6]
                else: want=D|(8+10*(i-232))*0x010101
                t=term(f'\33[{48 if bg else 38};5;{i}mX'.encode())
                self.assertEqual(t.cells[0][0][2 if bg else 1],want,(bg,i))
    def test_index_out_of_range_ignored(self):
        t=term(b'\33[31m\33[38;5;256mA'); self.assertEqual(t.cells[0][0],(65,1,0))
    def test_palette_entries_follow_osc_p(self):
        t=term(b'\33[38;5;1mA\33[38;2;170;0;0mB\33]P1123456')
        rgb=[REF['colour_rgb'](c[1],t.palette) for c in t.cells[0][:2]]
        self.assertEqual(rgb,[0x123456,0xaa0000])

class Truecolour(unittest.TestCase):
    def test_measured_rgb_cube(self):
        # px226: the 19,683 samples the VT was measured with, each drawn as itself
        rows=(pathlib.Path(__file__).resolve().parent/'rgb70.rows').read_text().splitlines()
        self.assertEqual(len(rows), 19683)
        for line in rows:
            _,r,g,b,_fg,_bg=line.split()
            t=term(('\33[38;2;%s;%s;%smX\33[0;48;2;%s;%s;%smX' % (r,g,b,r,g,b)).encode())
            want=D|(int(r)<<16)|(int(g)<<8)|int(b)
            self.assertEqual((t.cells[0][0][1],t.cells[0][1][2]),(want,want),line)
    def test_components_wrap_to_a_byte(self):
        t=term(b'\33[38;2;256;0;0mA\33[38;2;999;0;0mB')
        self.assertEqual([c[1] for c in t.cells[0][:2]],[D|0,D|0xe70000])
    def test_incomplete_group(self):
        t=term(b'\33[31;38;2;255;0mA\33[0;38;2mB')
        self.assertEqual(t.cells[0][:2],[(65,1,0),(66,7,0)])
    def test_default_is_not_a_direct_colour(self):
        t=term(b'\33[38;2;170;170;170mA\33[39mB\33[48;2;0;0;0mC\33[49mD')
        self.assertEqual(t.cells[0][:4],[(65,D|0xaaaaaa,0),(66,7,0),(67,7,D|0),(68,7,0)])
    def test_bold_leaves_a_direct_colour(self):
        t=term(b'\33[1;38;2;0;128;255mA\33[0;1;38;5;1mB\33[0;1;38;5;21mC')
        self.assertEqual(t.cells[0][:3],[(65,D|0x0080ff,0),(66,9,0),(67,D|0x0000ff,0)])
    def test_inverse(self):
        t=term(b'\33[38;2;255;128;0;48;2;0;64;0;7mA\33[0;1;7;48;2;10;20;30mB\33[0;31;7mC')
        self.assertEqual(t.cells[0][:3],[(65,D|0x004000,D|0xff8000),(66,D|0x0a141e,7),(67,0,1)])
    def test_attributes_over_a_direct_colour(self):
        # px226 (the owner's rulings): dim draws the colour at 2/3 of each channel, italic keeps it,
        # underline keeps it and lights the glyph's underline row
        t=term(b'\33[2;38;2;200;100;50mA\33[0;3;38;5;196mB\33[0;4;38;2;1;2;3mC\33[0;38;2;1;2;3;4:3mD\33[4:0mE')
        self.assertEqual([c[1] for c in t.cells[0][:5]],[D|0x854221,D|0xff0000,D|0x010203|UL,D|0x010203|UL,D|0x010203])
    def test_attributes_over_a_palette_colour_as_before(self):
        t=term(b'\33[2;31mA\33[0;3;31mB\33[0;4;31mC\33[0;2;3;4;38;5;1mD')
        self.assertEqual([c[1] for c in t.cells[0][:4]],[8,2,6,2])
    def test_dim_white_and_inverse(self):
        t=term(b'\33[2;38;2;255;255;255mA\33[7mB')
        self.assertEqual(t.cells[0][:2],[(65,D|0xaaaaaa,0),(66,0,D|0xaaaaaa)])
    def test_no_underline_row_on_an_erase(self):
        t=term(b'\33[4;38;2;1;2;3mX\33[K',3,1)
        self.assertEqual(t.cells[0],[(88,D|0x010203|UL,0),(32,D|0x010203,0),(32,D|0x010203,0)])
    def test_underline_row_drawn(self):
        t=term(b'\33[4;38;2;1;2;3m \33[0m ',2,1)
        t.visible=False
        px=REF['render'](t,REF['font_glyphs'](),16,16)
        rows=[bytes(px[(y*16)*3:(y*16+8)*3]) for y in range(16)]
        self.assertEqual(rows[15],bytes([1,2,3])*8)
        self.assertEqual(set(rows[:15]),{bytes(24)})
        self.assertEqual(bytes(px[(15*16+8)*3:(15*16+16)*3]),bytes(24))
    def test_erase_in_a_direct_background(self):
        t=term(b'\33[48;2;1;2;3m\33[2J',4,2)
        self.assertEqual({c for row in t.cells for c in row},{(32,7,D|0x010203)})
    def test_underline_colour_read_and_not_drawn(self):
        t=term(b'\33[58;2;1;2;3mA\33[58;5;7mB\33[0;4;58;5;1mC\33[0;58;2mD\33[0;59mE')
        self.assertEqual(t.cells[0][:5],[(65,7,0),(66,7,0),(67,6,0),(68,7,0),(69,7,0)])
    def test_underline_colour_colon_form(self):
        t=term(b'\33[58:2::1:2:3mA\33[58:5:9;1mB')
        self.assertEqual(t.cells[0][:2],[(65,7,0),(66,15,0)])
    def test_underline_style(self):
        t=term(b'\33[4:3mA\33[24mB\33[4:0mC\33[4;3mD')
        self.assertEqual(t.cells[0][:4],[(65,6,0),(66,7,0),(67,7,0),(68,2,0)])

class Palette(unittest.TestCase):
    def test_every_entry_and_reset(self):
        default=term(b'').palette
        for n in range(16):
            value=0x102030+n*0x0b0907
            t=term(('A\33]P%x%06x' % (n,value)).encode())
            self.assertEqual(t.palette[n],value)
            self.assertEqual(t.cells[0][0],(65,7,0))
            self.assertEqual([c for i,c in enumerate(t.palette) if i!=n],
                             [c for i,c in enumerate(default) if i!=n])
            for b in b'\33]R': t.feed(b)
            self.assertEqual(t.palette,default)
    def test_palette_is_shared_across_screens(self):
        t=term(b'\33]P1123456\33[?1049h\33]P2654321\33[?1049l')
        self.assertEqual(t.palette[1:3],[0x123456,0x654321])

class Editing(unittest.TestCase):
    def test_character_edits_clamp_and_keep_cursor(self):
        for op,want in [('@','ab  c'),('P','abe  '),('X','ab  e')]:
            t=term(('abcde\33[1;3H\33[2'+op).encode(),5,3)
            self.assertEqual(''.join(chr(c[0]) for c in t.cells[0]),want)
            self.assertEqual((t.cx,t.cy),(2,0))
    def test_region_rejects_one_line_and_out_of_range(self):
        for margin in ('2;2','2;999','3;2'):
            t=term(('\33[3;4H\33['+margin+'r').encode(),8,5)
            self.assertEqual((t.top,t.end,t.cx,t.cy),(0,5,3,2))
    def test_region_scroll_keeps_surroundings(self):
        t=term(b'a\r\nb\r\nc\r\nd\33[2;3r\33[3;1HX\nY',4,4)
        self.assertEqual([r[0][0] for r in t.cells],[97,88,32,100])
        self.assertEqual(t.cells[2][1][0],89)
    def test_line_edit_above_top_and_at_bottom(self):
        t=term(b'a\r\nb\r\nc\r\nd\33[2;3r\33[1;2H\33[2L',4,4)
        self.assertEqual([r[0][0] for r in t.cells],[32,32,97,100])
        t=term(b'a\r\nb\r\nc\33[2;3r\33[3;2H\33[M',4,4)
        self.assertEqual([r[0][0] for r in t.cells],[97,98,99,32])

class Attributes(unittest.TestCase):
    def test_precedence_and_inverse(self):
        t=term(b'\33[31;44;1;7mA\33[0;31;44;2;7mB')
        self.assertEqual(t.cells[0][:2],[(65,12,1),(66,12,0)])
    def test_record_blink_without_animation(self):
        t=term(b'\33[5mA\33[25mB')
        self.assertEqual(t.cells[0][:2],[(65,7,BLINK),(66,7,0)])
    def test_rgb_leaves_bold_alone(self):
        # px226: the VT's nearest of 16 set bold (its 30 then drew 8); PAX's 38;2 does not
        t=term(b'\33[38:2::10:200:30mA\33[0;38;2;255;0;0;39mB')
        self.assertEqual(t.cells[0][:2],[(65,0,0),(66,7,0)])
    def test_save_rendition_flags(self):
        t=term(b'\33[31;2;3;4;5m\33' b'7\33[0m\33' b'8A')
        self.assertEqual(t.cells[0][0],(65,2,BLINK))
    def test_save_direct_colours(self):
        t=term(b'\33[38;2;1;2;3;48;5;100m\33' b'7\33[0m\33' b'8A\33[0;48;2;9;9;9m\33[?1049h\33[0m\33[?1049lB')
        self.assertEqual(t.cells[0][:2],[(65,D|0x010203,D|0x878700),(66,7,D|0x090909)])

class Osc(unittest.TestCase):
    def test_bel_and_st(self):
        for end in (b'\7',b'\33\\'):
            t=term(b'A\33]52;c;eA=='+end+b'B')
            self.assertEqual(t.cells[0][:3],[(65,7,0),(66,7,0),(32,7,0)])
    def test_any_esc_ends_it(self):
        # the VT's OSC-ESC and OSC-C0 rows: a C0 byte inside is consumed,
        # any ESC ends the string and starts the next sequence
        t=term(b'A\33]52;ignored\n\33[31mZ')
        self.assertEqual((t.cy,t.cx),(0,2)); self.assertEqual(t.cells[0][1],(90,1,0))
    def test_palette_string(self):
        t=term(b'A\33]P1ff0000B\33]RC'); self.assertEqual(''.join(chr(c[0]) for c in t.cells[0][:3]),'ABC')

class Save(unittest.TestCase):
    def test_position_and_attributes(self):
        t=term(b'\33[31m\33[3;5H\0337\33[32m\33[H\0338X')
        self.assertEqual(t.cells[2][4],(88,1,0)); self.assertEqual((t.cy,t.cx),(2,5))

class Alternate(unittest.TestCase):
    def test_restore(self):
        t=term(b'MAIN\33[?1049h\33[Halt\33[?1049lX')
        self.assertEqual(''.join(chr(c[0]) for c in t.cells[0][:6]),'MAINX ')
    def test_entry_and_nested(self):
        t=term(b'MAIN\33[?1049hA\33[?1049hB')
        self.assertEqual(''.join(chr(c[0]) for c in t.cells[0][:7]),'    AB ')
        self.assertEqual((t.cy,t.cx),(0,6))
    def test_restore_attributes(self):
        t=term(b'\33[31mMAIN\33[?1049h\33[32mA\33[?1049lB')
        self.assertEqual(t.cells[0][4],(66,1,0))
    def test_scroll_both(self):
        t=term(b'A\r\nB\r\nC\r\nD',4,3)
        saved=[row[:] for row in t.cells]
        for b in b'\33[?1049h\33[HX\r\nY\r\nZ\r\nW': t.feed(b)
        self.assertEqual([row[0][0] for row in t.cells],[89,90,87])
        for b in b'\33[?1049l': t.feed(b)
        self.assertEqual(t.cells,saved)
        for b in b'\r\nE': t.feed(b)
        self.assertEqual([row[0][0] for row in t.cells],[67,68,69])

class Cursor2(unittest.TestCase):
    def test_visibility(self):
        t=term(b'\33[?25lA'); self.assertFalse(t.visible)
        for b in b'\33[?25h': t.feed(b)
        self.assertTrue(t.visible)
    def test_shape_recorded(self):
        t=term(b'\33[6 qA'); self.assertEqual(t.shape,6); self.assertEqual(t.cells[0][0],(65,7,0))
        for b in b'\33[7 q\33[2;3 q': t.feed(b)
        self.assertEqual(t.shape,6)
    def test_backspace_at_the_margin(self):
        t=term(b'\33[1;79HAB\10C',80,25)
        self.assertEqual([c[0] for c in t.cells[0][78:]],[67,66]); self.assertEqual((t.cx,t.wrap),(79,False))
    def test_next_previous_line(self):
        t=term(b'\33[3;5H\33[2EX\33[1FY'); self.assertEqual((t.cells[4][0][0],t.cells[3][0][0]),(88,89))

class Answers(unittest.TestCase):
    def test_queries(self):
        t=term(b'\33[c\33Z\33[5n\33[3;5H\33[6n\33[?6n\33[>c')
        self.assertEqual(bytes(t.answers),b'\33[?6c\33[?6c\33[0n\33[3;5R\33[3;5R')
    def test_wrap_report(self):
        t=term(b'\33[1;80HX\33[6n',80,25); self.assertEqual(bytes(t.answers),b'\33[1;80R')

class Scroll(unittest.TestCase):
    def test_new_row_in_the_background(self):
        t=term(b'\33[3;1H\33[44mA\r\nB',4,3)
        self.assertEqual(t.cells[2],[(66,7,4),(32,7,4),(32,7,4),(32,7,4)])

if __name__=='__main__': unittest.main(verbosity=2)
