"""Exercise the public Second 121 simulation in Apple Safari on macOS.

Run sudo safaridriver --enable once, then python3 scripts/second121_safari.py.
Uses Apple's driver and the Python standard library. No feedback forms, accounts,
actual purchases, or third-party test services. Layout frames are desktop Safari
at phone widths, not iOS devices.
"""
import json
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

SITE = 'https://second-121.samq2106.chatgpt.site/'
DRIVER = 'http://127.0.0.1:4444'
ELEMENT = 'element-6066-11e4-a52e-4f735466cecf'
session = ''


def request(path, data=None, method=None):
    payload = None if data is None else json.dumps(data).encode()
    req = Request(DRIVER + session + path, data=payload, method=method,
                  headers={'Content-Type': 'application/json'})
    try:
        with urlopen(req, timeout=50) as result:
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
    until(lambda: js('return !!(' + expression + ')'), expression, seconds)


def visit(path):
    request('/url', {'url': SITE + path})
    wait_for("document.readyState === 'complete' && document.querySelector('#screen, #records, iframe')")


def click(css):
    until(lambda: js('return !!document.querySelector(arguments[0])', css), css)
    key = request('/element', {'using': 'css selector', 'value': css})[ELEMENT]
    request('/element/' + key + '/click', {})


def flight():
    visit('')
    wait_for("document.querySelector('#film video').getAttribute('src')===null")
    click('#screen [data-guide="buy"]')
    wait_for("document.querySelector('.fareSum')?.innerText.includes('€363')")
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
          return {width:w.innerWidth,height:w.innerHeight,doc:doc.documentElement.scrollWidth,
                 bottom:Math.ceil(Math.max(...buttons.map(b=>b.bottom))),
                 separate:buttons.length===2 && buttons[0].right<=buttons[1].left,
                 minTap:Math.min(...buttons.map(b=>b.height))};
        """)
        print('Safari viewport', result)
        assert result['width'] == width and result['height'] == height
        assert result['doc'] <= width and result['bottom'] <= height
        assert result['separate'] and result['minTap'] >= 44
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
        try:
            return request('/status') is not None
        except URLError:
            return False
    until(ready, 'Safari driver did not start')
    info = request('/session', {'capabilities': {'alwaysMatch': {'browserName': 'safari'}}})
    session = '/session/' + info['sessionId']
    try:
        print('Browser', info['capabilities']['browserName'], info['capabilities']['browserVersion'])
        assert info['capabilities']['browserName'].lower() == 'safari'
        failures = []
        for test in (flight, layouts, decisions, movie):
            try:
                test()
            except Exception as exc:
                print('FAIL', test.__name__, str(exc))
                failures.append(test.__name__)
        if failures:
            raise SystemExit('Failed checks: ' + ', '.join(failures))
    finally:
        request('', method='DELETE')


if __name__ == '__main__':
    driver = subprocess.Popen(['/usr/bin/safaridriver', '-p', '4444'])
    try:
        main()
    finally:
        driver.terminate()
        driver.wait(timeout=10)
