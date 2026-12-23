# PDF export decision

## Must-have requirements and constraints

- Generate PDFs that reproduce the current invoice template set, including its layout and page-break behavior.
- Run in a serverless Node 20 function with a 50 MB deployment limit and no system packages.
- Use an MIT, BSD, or Apache-2.0 license.
- Keep monthly dependency and infrastructure cost under $100 for 50,000 PDFs.
- Ship within two weeks.

## Decision weights

- Fit with invoice templates and page breaks: 35%
- Operational cost: 25%
- Delivery speed: 20%
- Maintenance and ecosystem health: 20%
