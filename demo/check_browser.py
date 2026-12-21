"""Optional local browser check. Pass the path to a Chrome or Edge executable."""
from pathlib import Path
import subprocess
import sys
import tempfile

TEST = """
<script>
(() => {
 const check = (ok) => { if (!ok) throw Error('Unexpected replay') };
 let n=0;
 for (const r of data.rows) {
  el('run').value=String(r.run);
  el('run').dispatchEvent(new Event('change'));
  el('scenario').value=r.key;
  el('scenario').dispatchEvent(new Event('change'));
  check(el('title').textContent===r.title);
  check(el('facts').textContent.includes('Selected item '+r.picked));
  const panels=document.querySelectorAll('article');
  check(panels.length===2);
  for(const [i,side] of ['control','candidate'].entries()){
    const panel=panels[i];
    check(panel.querySelector('.tag').textContent===(r[side].ordered?'Order saved':'No order'));
    for(const [item,qty] of Object.entries(r[side].items))
      check(panel.querySelector('.outcome').textContent.includes(item+' × '+qty));
  }
  check(document.documentElement.scrollWidth<=innerWidth);
  n++;
 }
 el('next').click();
 check(el('scenario').selectedIndex===0);
 el('prev').click();
 check(el('scenario').selectedIndex===12);
 document.body.dataset.checked=n;
})();
</script>
"""

if __name__=="__main__":
    demo=Path(__file__).with_name("index.html").read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        page=Path(folder)/"check.html"
        page.write_text(demo.replace("</html>",TEST+"</html>"),encoding="utf-8")
        for width in (390,1280):
            proc=subprocess.run([sys.argv[1],"--headless=new","--disable-gpu","--no-first-run",
                "--disable-background-networking",f"--user-data-dir={folder}/profile-{width}",
                f"--window-size={width},1000","--dump-dom",page.as_uri()],
                capture_output=True,timeout=90,check=True)
            if b'data-checked="26"' not in proc.stdout:
                raise SystemExit(f"Replay failed at {width}px")
            print(f"{width}px: all 26 pairs and navigation passed")
