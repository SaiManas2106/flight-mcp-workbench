"""Exercise the public Second 121 simulation in Apple Safari on macOS.

Run sudo safaridriver --enable once, then python3 scripts/second121_safari.py.
Uses Apple's driver and the Python standard library. No feedback forms, accounts,
actual purchases, or third-party test services. The optional --simulator flag runs extra diagnostics with a booted
iPhone simulator specified by SIMULATOR_ID. The workflow instead tests mobile taps
with native XCTest in scripts/second121-touch.
"""
import json
import os
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

SITE = 'https://second-121.samq2106.chatgpt.site/'

ELEMENT = 'element-6066-11e4-a52e-4f735466cecf'
session = ''
MOBILE = '--simulator' in sys.argv
PORT = '4445' if MOBILE else '4444'
DRIVER = 'http://127.0.0.1:' + PORT


def request(path, data=None, method=None):
    payload = None if data is None else json.dumps(data).encode()
    req = Request(DRIVER + session + path, data=payload, method=method,
                  headers={'Content-Type': 'application/json'})
    try:
        with urlopen(req, timeout=150 if MOBILE and path == '/session' else 60) as result:
            return json.loads(result.read())['value']
    except HTTPError as exc:
        raise RuntimeError(exc.read().decode()[:900]) from exc


def js(source, *args):
    return request('/execute/sync', {'script': source, 'args': list(args)})


def until(condition, message, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return
        time.sleep(0.2)
    raise AssertionError(message)


def wait_for(expression, seconds=15):
    until(lambda: js('return !!(' + expression + ')'), expression, seconds * (2 if MOBILE else 1))


def visit(path):
    request('/url', {'url': SITE + path})
    wait_for("document.readyState === 'complete' && document.querySelector('#screen, #records, iframe')")


missed = []


def click(css):
    until(lambda: js('return !!document.querySelector(arguments[0])', css), css)
    key = request('/element', {'using': 'css selector', 'value': css})[ELEMENT]
    if not MOBILE:
        request('/element/' + key + '/click', {})
        return
    # In a simulator a successful driver response alone does not establish
    # input delivery. Listen in capture phase, before the site updates a view.
    js("""
       const selector=arguments[0], control=document.querySelector(selector);
       if (!window.s121Events) {
         window.s121Events=[];
         for(const type of ['pointerdown','pointerup','click'])
           document.addEventListener(type, ev=>{
             const hit=ev.target.closest(window.s121Target);
             window.s121Events.push([type,ev.isTrusted,!!hit,ev.target.tagName]);
           },true);
       }
       window.s121Target=selector;
       window.s121Events=[];
       if (control.getBoundingClientRect().bottom>visualViewport.height ||
           control.getBoundingClientRect().top<0) control.scrollIntoView({block:'center'});
    """, css)
    until(lambda: js("""
       const e=document.querySelector(arguments[0]),r=e.getBoundingClientRect();
       return e.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));
    """, css), 'The control is obscured: '+css)
    for mode in ('touch', 'click'):
        if mode=='touch':
            try:
                request('/actions', {'actions':[{
                    'type':'pointer','id':'finger','parameters':{'pointerType':'touch'},
                    'actions':[
                        {'type':'pointerMove','duration':0,'origin':{ELEMENT:key},'x':0,'y':0},
                        {'type':'pointerDown','button':0},
                        {'type':'pause','duration':110},
                        {'type':'pointerUp','button':0}
                    ]
                }]})
            except RuntimeError as exc:
                print('Touch driver response:',str(exc)[:220])
        else:
            request('/element/' + key + '/click', {})
        try:
            until(lambda: js("return window.s121Events.some(e=>e[0]==='click'&&e[1]&&e[2])"),
                  'No trusted click delivered', 2)
            print('Trusted',mode,css)
            return
        except AssertionError:
            print('No trusted input',mode,css,js('return window.s121Events'))
    # Isolate application behavior from input delivery. Keep the run red
    # if any control required this diagnostic fallback.
    missed.append(css)
    print('DIAGNOSTIC DOM click only',css)
    js("""
        if (arguments[0]==='#filmStart') document.querySelector('#film video').muted=true;
        document.querySelector(arguments[0]).click()
    """,css)


def mobile_layout():
    visit('')
    wait_for("document.fonts.status==='loaded'")
    metrics = js("""
      const box = s => document.querySelector(s).getBoundingClientRect();
      const a = box('[data-guide="buy"]'), b = box('[data-guide="check"]');
      const art = box('.intro .art');
      const airports = Array.from(document.querySelectorAll('.art .airport .outline'),
          e => e.getBoundingClientRect());
      return {width:innerWidth, height:innerHeight, viewport:visualViewport.height,
          content:document.documentElement.scrollWidth,
          separate:a.right<=b.left && Math.min(a.height,b.height)>=44,
          bottom:Math.max(a.bottom,b.bottom),
          map:airports.length===2 && airports.every(r=>r.top>=art.top && r.bottom<=art.bottom)};
    """)
    print('Mobile Safari phone layout', metrics)
    assert metrics['width'] == 440 and metrics['content'] <= metrics['width']
    assert metrics['bottom'] <= metrics['viewport'] and metrics['separate'] and metrics['map']
    print('PASS  iPhone choices and route endpoints')


def flight():
    visit('')
    wait_for("document.querySelector('#film video').getAttribute('src')===null")
    click('#screen [data-guide="buy"]')
    wait_for("document.querySelector('.fareSum')?.innerText.includes('€363')")
    if MOBILE:
        assert js("""
          const rect = el=>el.getBoundingClientRect();
          const rows=Array.from(document.querySelectorAll('.fareItem'),rect);
          const equation=rect(document.querySelector('.fareSum'));
          return rows.length===2 && rows[0].bottom<=rows[1].top && rows[1].bottom<=equation.top
              && equation.right<=innerWidth && document.documentElement.scrollWidth<=innerWidth;
        """), 'Overlapping or clipped receipt'
    click('#screen [data-guide="check"]')
    wait_for("document.querySelector('[data-stage=check] .summaryTicket')?.innerText.includes('€180')")
    print('PASS  One trip, €363 duplicate and €180 recovery')


def layouts():
    visit('stage')
    wait_for("document.querySelector('iframe')?.contentDocument?.querySelector('#screen [data-guide=buy]')")
    for width, height in [(320, 568), (375, 667), (390, 844), (440, 807), (440, 956)]:
        js("""
          const picker=document.querySelector('select');
          picker.value=arguments[0];
          picker.dispatchEvent(new Event('change'));
        """, f'{width},{height}')
        wait_for("document.querySelector('iframe').contentDocument.fonts.status==='loaded'")
        result = js("""
          const frame=document.querySelector('iframe');
          const doc=frame.contentDocument, w=frame.contentWindow;
          const buttons=Array.from(doc.querySelectorAll('#screen .choice .actions button'),
                                   b=>b.getBoundingClientRect());
          const art=doc.querySelector('.art').getBoundingClientRect();
          const airports=Array.from(doc.querySelectorAll('.art .airport .outline'),e=>e.getBoundingClientRect());
          const buttonsUseNativeTaps=Array.from(doc.querySelectorAll('#screen .choice .actions button'))
              .every(b=>w.getComputedStyle(b).touchAction==='manipulation');
          return {nativeTaps:buttonsUseNativeTaps,map:airports.length===2 && airports.every(r=>r.top>=art.top && r.bottom<=art.bottom),
                 width:w.innerWidth,height:w.innerHeight,doc:doc.documentElement.scrollWidth,
                 bottom:Math.ceil(Math.max(...buttons.map(b=>b.bottom))),
                 separate:buttons.length===2 && buttons[0].right<=buttons[1].left,
                 minTap:Math.min(...buttons.map(b=>b.height))};
        """)
        print('Safari viewport', result)
        assert result['width'] == width and result['height'] == height
        assert result['doc'] <= width and result['bottom'] <= height
        assert result['separate'] and result['minTap'] >= 44 and result['map']
        assert result['nativeTaps'], 'Expected the release with native tap handling'
    print('PASS  Five phone-size flight frames in desktop Safari')


def decisions():
    visit('check')
    click('[data-rule="verify"]')
    click('#records [data-case="saved"] summary')
    wait_for("location.search.includes('rule=verify') && location.search.includes('cases=saved')")
    request('/refresh', {})
    wait_for("document.querySelector('#records details[data-case=saved][open]') && "
             "document.querySelector('#fraction').textContent==='4 / 4'")
    print('PASS  Selected rule, score and evidence survive a reload')
    visit('#boundary')
    click('[data-strategy="discount"]')
    until(lambda: js("return Array.from(document.querySelectorAll('[data-cent]')).some(e=>e.textContent==='€175.01')"),
          'Missing price')
    cent = js("return Array.from(document.querySelectorAll('[data-cent]')).find(e=>e.textContent==='€175.01').dataset.cent")
    assert cent in ('0', '1', '2')
    click('[data-cent="' + cent + '"]')
    click('[data-strategy="fixed"]')
    wait_for("document.querySelector('#bOutcome').textContent==='One seat recovered.' && "
             "document.querySelector('#bAll').textContent==='76/76'")
    print('PASS  €175.01 recovery agrees with the receipt and full suite')


def movie():
    visit('#watch')
    wait_for("document.querySelector('#film[open] #chapters') && document.querySelector('video').paused")
    assert js("return document.querySelector('#filmStart').innerText.includes('Paid twice?')")
    click('#filmStart')
    try:
        wait_for("document.querySelector('video').currentTime > 0.1 && document.querySelector('video').videoWidth>0", 30)
        for css, start in [('#chapters [data-at="47"]', 47), ('#chapters [data-at="15"]', 15),
                           ('#film .stamp[aria-label="Play from 0:07"]', 7)]:
            if start == 7:
                click('#film summary')
            click(css)
            until(lambda: js("""const v=document.querySelector('video'), t=arguments[0];
                 return v.readyState>=2 && !v.seeking && !v.paused && v.currentTime>=t && v.currentTime<t+5""",
                             start), 'Seek failed '+str(start), 25)
            assert js("""
              const film=document.querySelector('#film');
              const v=film.querySelector('video').getBoundingClientRect();
              const head=film.querySelector('h2').getBoundingClientRect();
              return v.top>=head.bottom && v.left>=0 && v.right<=innerWidth+1 &&
                     film.scrollWidth<=film.clientWidth+1;
            """), 'Player hidden under title or clipped'
            print('PASS  Playback at', start, 'seconds')
        assert js("return document.querySelector('#film .filmLinks a').getAttribute('href') === 'vendure.html'")
        print('Delivery', js("return document.querySelector('video').currentSrc.split('/').pop()"))
        click('#film form button')
        wait_for("!document.querySelector('#film').open && document.querySelector('video').paused")
        print('PASS  Direct film link, forward/backward jumps, transcript and close')
    except Exception:
        print(js("""const v=document.querySelector('video');
           return {error:v.error?.message||'', ready:v.readyState,network:v.networkState,paused:v.paused,
               time:v.currentTime,seekable:v.seekable.length,source:v.currentSrc.split('/').pop()};"""))
        raise


def main():
    global session
    def ready():
        if driver.poll() is not None:
            raise RuntimeError(f'Apple driver exited with status {driver.returncode}')
        try:
            return request('/status') is not None
        except URLError:
            return False
    print('Waiting for Apple driver on port', PORT)
    until(ready, 'Safari driver did not start', 150 if MOBILE else 40)
    print('Apple driver ready')
    caps = {'browserName': 'safari'}
    if MOBILE:
        caps.update({'platformName': 'iOS', 'safari:useSimulator': True,
                     'safari:deviceUDID': os.environ['SIMULATOR_ID']})
    try:
        info = request('/session', {'capabilities': {'alwaysMatch': caps}})
    except RuntimeError as exc:
        if not MOBILE or 'session not created' not in str(exc):
            raise
        print('Mobile Safari is still launching. Retrying once.')
        subprocess.run(['xcrun','simctl','launch',os.environ['SIMULATOR_ID'],'com.apple.mobilesafari'],check=True)
        info = request('/session', {'capabilities': {'alwaysMatch': caps}})
    session = '/session/' + info['sessionId']
    try:
        print('Browser', info['capabilities']['browserName'], info['capabilities']['browserVersion'])
        assert info['capabilities']['browserName'].lower() in ('safari', 'mobile safari')
        if MOBILE:
            print('Mobile platform', info['capabilities']['platformName'])
            assert info['capabilities']['platformName'].lower().startswith('ios')
        failures = []
        for test in (mobile_layout if MOBILE else layouts, flight, decisions, movie):
            try:
                test()
            except Exception as exc:
                print('FAIL', test.__name__, str(exc))
                failures.append(test.__name__)
        if missed:
            print('Missing trusted taps:',missed)
            failures.append('iOS input delivery')
        if failures:
            raise SystemExit('Failed checks: ' + ', '.join(failures))
    finally:
        request('', method='DELETE')


if __name__ == '__main__':
    driver = subprocess.Popen(['/usr/bin/safaridriver', '-p', PORT])
    try:
        main()
    finally:
        driver.terminate()
        driver.wait(timeout=45)
