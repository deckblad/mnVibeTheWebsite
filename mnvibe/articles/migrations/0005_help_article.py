"""The Help article: submission guidelines, shown at /help and accepted at sign-up."""

from django.db import migrations
from django.utils import timezone

# The text as written on dev (2026-12-13); edited on the site after this with the article editor.
BODY = "<h2>About</h2>\n<p>mnVibe exists as a platform to promote local DIY electronic music events. The goal is to provide a direct stream of information to visitors. An alternative to the toxic shitposting soul-sucking social media hellholes. Free of comments, likes, social engineering and marketing garbage. As of Oct 2026, mnVibe sees roughly 3000 unique visitors per month. mnVibe is built on a custom Python/DJango stack as an open source GPL-3.0 community <a href=\"https://github.com/deckblad/mnVibeTheWebsite\" target=\"_blank\" rel=\"noopener noreferrer\">project</a>.</p>\n<h2>Submission Guidelines</h2>\n<h3>General</h3>\n<ul>\n<li>New members’ posts are reviewed by a moderator before they appear on the site. Once enough of your posts have been published, you may be allowed to publish outright.</li>\n<li>New shows, media, artists, venues, promoters and labels appear on the site 24 hours after your last change to them, even if a moderator publishes them sooner. Changing one again starts its 24 hours over. You can add up to 5 new shows and media items an hour.</li>\n<li>Always check to see if what you’re about to post already exists. You will be prompted on save if something does already exist.</li>\n<li>It’s best to have created related records, artist, label, promoter, venues, before creating events or media posts.</li>\n<li>You can only edit content that you have authored yourself. Admins can change author ownership of content to other people.</li>\n<li>No ALLCAPS anything ever except for trademarked artist, label and promoter names. Event names should be capped normally.</li>\n<li>No BOLD text in titles. Only for headers on body/bio sections.</li>\n<li>Pasting into the richtext description input will clear all font color and background colors.</li>\n<li>No all-centered text. Make things legible and readable.</li>\n<li>No AI Slop graphics. Either employ a person to make something or take your time to refine an idea into something that doesn't look uncanney and grotesque. I don’t give a fuck how bad you are at photoshop. Make something bad on purpose if you can't make something good. Be your own editor and producer. Show intent and thoughtfulness.</li>\n<li>Emojis only in bio/body text. Not in titles.</li>\n<li>No competitive bullshit. Don’t game the system with “AAA” prefixes on names, dishonest start times, attention grabbing text, etc. We respect all artists and promoters equally. All events should have equal visibility. There is no favoritism here.</li>\n</ul>\n<h3>Artists and Promoters</h3>\n<ul>\n<li>Alpha. How we sort their name in alphabetical lists.\n<ul>\n<li>Exclude “The, Dr, Mr etc”&nbsp; ie: “Mr Bill” would be “B”</li>\n<li>Use last name for real name. Ie: “Danny Tenaglia” would be “T”</li>\n</ul>\n</li>\n</ul>\n<h3>Venue Guidelines</h3>\n<ul>\n<li>Triple-check the address and resultant map link. Please don't send your customers to the wrong address.</li>\n</ul>"


def add(apps, schema_editor):
    Article = apps.get_model("articles", "Article")
    if Article.objects.filter(page="help").exists():
        return
    slug, n = "submission-guidelines", 1
    while Article.objects.filter(slug=slug).exists():
        n += 1
        slug = f"submission-guidelines-{n}"
    Article.objects.create(title="Submission Guidelines", slug=slug, page="help", body=BODY,
                           status="published", published_at=timezone.now())


def remove(apps, schema_editor):
    apps.get_model("articles", "Article").objects.filter(page="help").delete()


class Migration(migrations.Migration):
    dependencies = [("articles", "0004_article_page")]
    operations = [migrations.RunPython(add, remove)]
