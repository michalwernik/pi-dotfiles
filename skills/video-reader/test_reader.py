"""Offline regression tests. Run python3 -B -m unittest -v in this directory."""
import argparse
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import reader
import video_cache as cache


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_links(self):
        key = cache.identity('https://youtu.be/X1MnTPhnCfg?si=a')
        for url in ['https://www.youtube.com/watch?v=X1MnTPhnCfg&t=1','https://youtube.com/shorts/X1MnTPhnCfg']:
            self.assertEqual(key, cache.identity(url))
        for url in ['https://www.tiktok.com/@abc/photo/123','https://instagram.com/reel/ABC']:
            self.assertEqual(cache.identity(url), cache.identity(url+'/?utm_source=test'))
        self.assertNotEqual(key,cache.identity('https://youtu.be/X1MnTPhnCfa'))
        with self.assertRaises(ValueError):
            reader.remote('https://youtube.com.invalid/watch?v=X1MnTPhnCfg')

    def test_dubs(self):
        info = {'language':'en-US','automatic_captions':{'ar-orig':[{}],'en-orig':[{}]}}
        self.assertEqual(reader.track(info,None),('auto','en-orig'))
        self.assertEqual(reader.track(info,'ar'),('auto','ar-orig'))
        info['subtitles'] = {'en':[{}]}
        self.assertEqual(reader.track(info,None),('manual','en'))

    def test_ocr(self):
        def word(score,text):
            return '\t'.join(['5']+['0']*9+[str(score),text])
        data = '\n'.join([word(91,'AI'),word(11,'xx'),word(98,'42'),word(99,'~')])
        self.assertEqual(reader.ocr_text(data),'AI … 42')

    def test_cache(self):
        args = argparse.Namespace(list=None,frames='auto',count=2,at=None,speech=False,lang=None,no_ocr=False,refresh=False)
        def fake(src,args,work,out):
            (out/'timeline.txt').write_text('example')
            (out/'metadata.json').write_text('{}')
            return {'frames':[]}
        with patch.object(reader,'CACHE',self.root), patch.object(reader,'read',side_effect=fake):
            url = 'https://youtu.be/X1MnTPhnCfg'
            first = reader.process(url,args)
            self.assertFalse(first['cached'])
            self.assertTrue(reader.process(url+'?si=b',args)['cached'])
            directory = Path(first['timeline']).parent
            (directory/'result.json').write_text('{')
            self.assertFalse(reader.process(url,args)['cached'])
            args.lang = 'pl'
            self.assertFalse(reader.process(url,args)['cached'])
            self.assertEqual(len(list(self.root.iterdir())),2)

    def test_cleanup_guards_and_limits(self):
        def entry(n,age):
            d = self.root/f'{n:024x}'
            d.mkdir()
            (d/'timeline.txt').write_text('bytes')
            marker = d/cache.MARK
            marker.touch()
            stamp = time.time()-age
            os.utime(marker,(stamp,stamp))
            return d
        expired,old,new = entry(1,90000),entry(2,2000),entry(3,1000)
        unknown,link,busy,legacy = [entry(i,90000) for i in range(4,8)]
        (unknown/'my-file.txt').touch()
        (link/'metadata.json').symlink_to(unknown/'my-file.txt')
        (legacy/cache.MARK).unlink()
        with cache.locked(busy):
            cache.prune(self.root)
            self.assertFalse(expired.exists())
            self.assertTrue(old.exists())
            cache.prune(self.root,limit=10)
            self.assertFalse(old.exists())
            for d in (new,unknown,link,busy,legacy):
                self.assertTrue((d/'timeline.txt').exists())

    def test_silent_video(self):
        video = self.root/'silent.mp4'
        reader.run(reader.FF+['-f','lavfi','-i','color=blue:s=320x240:d=8','-f','lavfi','-i','anullsrc=r=16000:cl=mono','-t','8','-c:v','libx264','-c:a','aac',video])
        args = argparse.Namespace(frames='auto',count=2,at=None,speech=False,lang=None,no_ocr=True)
        result = reader.read(str(video),args,self.root,self.root)
        self.assertEqual(result['segments'],0)
        self.assertTrue(result['frames'])
        self.assertIn('No speech recognized',result['warnings'])


if __name__ == '__main__':
    unittest.main()
