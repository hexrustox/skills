# Candidates

## pdf-lib

Pure JavaScript, MIT license. Provides PDF drawing primitives but no HTML/CSS renderer, so we would implement the invoice layout and page-break behavior in code on top of it. No system packages and the bundle fits the deployment limit. Estimated implementation: two engineer-weeks for our template set. Has active releases and broad adoption. No per-document fee. We have not validated how its page-break output matches our current invoice template.

## puppeteer-core with chromium

Renders HTML/CSS accurately. Needs a Chromium binary that exceeds the 50 MB deployment limit and system libraries not available in the function. Active project, Apache-2.0 license.

## html2pdf-cloud

Hosted API. Renders templates accurately. Gives a 10,000-page free tier, then $0.02 per page, so 50,000 PDFs per month would cost about $800. We have not measured latency from our region.

## Internal @acme/pdf-kit

Wrapper used by the invoices service to render HTML/CSS with page breaks. Built on Chromium and deployed as a separate container, so it cannot run inside the function under the 50 MB limit. BSD-3-Clause license. Maintained by the billing team.
