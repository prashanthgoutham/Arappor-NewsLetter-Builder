from arappor.render.emailsafe import check_email_html

GOOD = ('<html><body><table width="600" style="width:600px"><tr><td>'
        '<img src="https://x.org/a.png" alt="A" width="100"><a href="https://x.org">x</a><a href="mailto:a@b.c">m</a>'
        '</td></tr></table></body></html>')


def test_good_html_passes():
    assert check_email_html(GOOD, final=True) == []


def test_emailsafe_flags_script_flex_relative_img():
    bad = ('<html><head><link rel="stylesheet" href="x.css"><script>1</script></head><body>'
           '<div style="display:flex">x</div><div style="position:absolute">y</div>'
           '<img src="newsletter-images/a.png" alt="A"><img src="https://x.org/b.png">'
           '<a href="/relative">r</a><table width="700"><tr><td></td></tr></table></body></html>')
    problems = " | ".join(check_email_html(bad, final=True))
    for needle in ("script", "stylesheet", "flex", "position", "absolute https", "alt", "/relative", "700"):
        assert needle in problems, needle


def test_draft_allows_local_images():
    html = GOOD.replace("https://x.org/a.png", "newsletter-images/a.png")
    assert check_email_html(html, final=False) == []
    assert check_email_html(html, final=True) != []
