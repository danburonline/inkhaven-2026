# Privacy

> What consciousness.ink does and does not do with visitor data: no accounts, no analytics scripts, no cookies of its own, a few settings kept in your browser, and X embeds on some pages.

This page describes what the site does, as built. It is a personal website by Daniel Burger, not a company. Last updated: 6 December 2026.

## The short version

The site has no accounts, comments, forms, newsletters, advertising or analytics scripts, and it sets no cookies of its own. It does not load web fonts from anywhere else: text uses the fonts already on your device. The pages are static files that Vercel delivers to you as they are.

## What stays in your browser

A few settings are saved in your browser's local storage on your own device. They are never sent to the server by the site.

- Your light, dark or automatic theme choice (key "theme").
- Whether the home page shows the list or the grid (key "home-view").
- Your reading position in each meditation, so you can pick up where you stopped (keys that start with "pos:").

Clearing the site data in your browser removes all of them.

## Offline copy

The site installs a service worker (sw.js). It keeps copies of pages you have opened, the home page, the glossary and the site's own scripts and images in your browser's cache, so they can be read without a connection. These copies live on your device. You can remove them by clearing site data or unregistering the service worker in your browser settings.

## Hosting and server logs

The site is hosted on Vercel. When you load a page, your browser connects to Vercel, which receives your IP address and the usual request details (the address requested, browser type, time). Vercel's own privacy policy applies to that processing. The site does not add any tracking of its own on top.

## X embeds

Some meditations embed a post from X. For those pages, the X script (platform.twitter.com) is only requested when an embed is about to scroll into view. When it loads, X receives your IP address and may set cookies or other identifiers under X's own policy. The embeds are marked with X's "do not track" setting (data-dnt). If you do not want this, you can read the same pages with the embed blocked; the link to the post stays visible.

## Links to other sites

Pages link to other sites, including X, Substack, GitHub and the sources the meditations cite. Those sites have their own privacy practices, which apply once you follow a link. The hover previews of reference links come from a file stored with the site, so hovering a link does not contact the other site.

## Search engines

After new pages are published, I run a script that tells search engines which support the IndexNow protocol (it is sent to api.indexnow.org, Bing and Yandex) the addresses of the site's public pages. That message contains page addresses and the site's public IndexNow key, and no visitor data.

## If you email me

If you write to [public@danielburger.online](mailto:public@danielburger.online), I receive your email address and your message. Writing is optional, and the site works the same without it. See the [contact page](https://consciousness.ink/contact/) for other ways to reach me.

## Changes

If the site starts to do anything new with visitor data, this page will be updated first and the date above will change.

---

[Home](https://consciousness.ink/) | [Glossary](https://consciousness.ink/glossary/) | [llms.txt](https://consciousness.ink/llms.txt) | [Full text](https://consciousness.ink/llms-full.txt) | [RSS](https://consciousness.ink/feed.xml) | [Sitemap](https://consciousness.ink/sitemap.xml)
