-- A draft cancellation has no financial side. Do not infer a missing day from updated_at.
ALTER TABLE invoices ADD COLUMN voided_on TEXT;
ALTER TABLE invoices ADD COLUMN voided_draft INTEGER;
ALTER TABLE payments ADD COLUMN reversed_on TEXT;
ALTER TABLE sample_tests ADD COLUMN agreed_rush_bp INTEGER;
ALTER TABLE credit_notes ADD COLUMN write_off INTEGER NOT NULL DEFAULT 0;
ALTER TABLE credit_notes ADD COLUMN discount_bp INTEGER;

UPDATE invoices SET
 voided_on = (SELECT substr(at,1,10) FROM audit_entries
              WHERE action='invoice.void' AND entity_id=invoices.id LIMIT 1),
 voided_draft = (SELECT json_extract(before_json,'$.status')='draft' FROM audit_entries
                 WHERE action='invoice.void' AND entity_id=invoices.id LIMIT 1)
 WHERE status='void';
UPDATE payments SET reversed_on = (SELECT substr(at,1,10) FROM audit_entries
    WHERE action='payment.reverse' AND entity_id=payments.id LIMIT 1) WHERE status='reversed';
UPDATE credit_notes SET write_off=1 WHERE id IN (
 SELECT (SELECT n.id FROM credit_notes n WHERE n.invoice_id=a.entity_id
         AND n.created_at<=a.at ORDER BY n.created_at DESC,n.rowid DESC LIMIT 1)
 FROM audit_entries a WHERE a.action='invoice.write_off');

UPDATE credit_notes SET discount_bp=(
    SELECT json_extract(d.after_json,'$.basis_points') FROM audit_entries d
    WHERE d.action='invoice.discount' AND d.entity_id=credit_notes.invoice_id
      AND credit_notes.number=(
          SELECT json_extract(n.after_json,'$.credit_note') FROM audit_entries n
          WHERE n.entity_id=d.entity_id AND n.action='invoice.credit' AND n.rowid<d.rowid
          ORDER BY n.rowid DESC LIMIT 1)
    LIMIT 1)
 WHERE invoice_id IN (SELECT entity_id FROM audit_entries WHERE action='invoice.discount');

-- Only repair invoices with an allocation history. The earlier unapply could erase
-- another receipt or import the balance of a completely different invoice.
UPDATE invoices SET paid_cents=coalesce((SELECT sum(amount_cents) FROM payment_allocations
 WHERE invoice_id=invoices.id AND reversed_at IS NULL),0)
 WHERE id IN (SELECT invoice_id FROM payment_allocations WHERE reversed_at IS NOT NULL)
 AND status NOT IN ('void','draft');
UPDATE invoices SET status=CASE WHEN paid_cents+credited_cents>=total_cents THEN 'paid'
 WHEN paid_cents>0 OR credited_cents>0 THEN 'part_paid' ELSE 'issued' END
 WHERE id IN (SELECT invoice_id FROM payment_allocations WHERE reversed_at IS NOT NULL)
 AND status NOT IN ('void','draft');
UPDATE payments SET status=CASE WHEN EXISTS (SELECT 1 FROM payment_allocations
 WHERE payment_id=payments.id AND reversed_at IS NULL) THEN 'allocated' ELSE 'received' END
 WHERE status<>'reversed' AND id IN (SELECT payment_id FROM payment_allocations
 WHERE reversed_at IS NOT NULL);

-- Keep the source even if a clerk replaces every line of the new draft.
CREATE TABLE rebuilt_work (
    invoice_id TEXT NOT NULL REFERENCES invoices(id),
    source_id TEXT NOT NULL REFERENCES invoices(id),
    sample_test_id TEXT NOT NULL REFERENCES sample_tests(id),
    PRIMARY KEY(invoice_id,source_id,sample_test_id)
);

CREATE TABLE line_corrections (
 id TEXT PRIMARY KEY, line_id TEXT NOT NULL REFERENCES invoice_lines(id),
 corrected_on TEXT NOT NULL, quantity INTEGER NOT NULL CHECK(quantity>=0),
 description TEXT NOT NULL, supplement_id TEXT REFERENCES invoices(id), reason TEXT NOT NULL
);

CREATE VIEW money_movements AS
WITH transfers AS (
 SELECT a.entity_id AS payment_id,substr(a.at,1,10) AS day,a.rowid AS seq,
        old.id AS previous_id,new.id AS next_id
 FROM audit_entries a JOIN clients old ON old.code=json_extract(a.before_json,'$.client')
 JOIN clients new ON new.code=json_extract(a.after_json,'$.client')
 WHERE a.action='payment.transfer'
)
SELECT i.issue_date AS day,'invoice' AS kind,i.number AS document,i.client_id,i.id AS invoice_id,
 NULL AS payment_id,1 AS units,i.net_cents AS net,i.tax_cents AS tax,i.total_cents AS billed,
 0 AS credited,0 AS paid,0 AS cash,i.tax_rate_bp AS rate,NULL AS method
 FROM invoices i WHERE i.status NOT IN ('draft','void') OR i.voided_draft=0
UNION ALL
SELECT voided_on,'void',number,client_id,id,NULL,-1,-net_cents,-tax_cents,-total_cents,
 0,0,0,tax_rate_bp,NULL FROM invoices WHERE voided_draft=0 AND voided_on IS NOT NULL
UNION ALL
SELECT n.issued_on,'credit',n.number,i.client_id,i.id,NULL,0,-n.net_cents,-n.tax_cents,
 0,n.amount_cents,0,0,i.tax_rate_bp,NULL FROM credit_notes n JOIN invoices i ON i.id=n.invoice_id
 WHERE i.status NOT IN ('draft','void') OR (i.voided_draft=0 AND n.issued_on<=i.voided_on)
UNION ALL
SELECT p.received_on,'payment',p.reference,coalesce((SELECT previous_id FROM transfers
 WHERE payment_id=p.id ORDER BY seq LIMIT 1),p.client_id),NULL,p.id,0,0,0,0,0,0,p.amount_cents,0,p.method
 FROM payments p WHERE p.status<>'reversed' OR p.reversed_on IS NOT NULL
UNION ALL
SELECT reversed_on,'reverse',reference,client_id,NULL,id,0,0,0,0,0,0,-amount_cents,0,method
 FROM payments WHERE reversed_on IS NOT NULL
UNION ALL
SELECT t.day,'transfer',p.reference,CASE WHEN sign=1 THEN next_id ELSE previous_id END,
 NULL,p.id,0,0,0,0,0,0,sign*p.amount_cents,0,p.method FROM transfers t
 JOIN payments p ON p.id=t.payment_id CROSS JOIN (SELECT 1 AS sign UNION ALL SELECT -1)
UNION ALL
SELECT r.refunded_on,'refund',p.reference,p.client_id,NULL,p.id,0,0,0,0,0,0,-r.amount_cents,0,r.method
 FROM payment_refunds r JOIN payments p ON p.id=r.payment_id
UNION ALL
SELECT substr(a.created_at,1,10),'apply',p.reference,i.client_id,i.id,p.id,0,0,0,0,0,a.amount_cents,
 0,0,p.method FROM payment_allocations a JOIN invoices i ON i.id=a.invoice_id
 JOIN payments p ON p.id=a.payment_id
UNION ALL
SELECT substr(a.reversed_at,1,10),'unapply',p.reference,i.client_id,i.id,p.id,0,0,0,0,0,-a.amount_cents,
 0,0,p.method FROM payment_allocations a JOIN invoices i ON i.id=a.invoice_id
 JOIN payments p ON p.id=a.payment_id WHERE a.reversed_at IS NOT NULL;

CREATE VIEW bill_postings AS
 SELECT invoice_id AS id,client_id,day AS issue_date,units,billed AS total_cents,
        net AS net_cents,tax AS tax_cents,rate AS tax_rate_bp
 FROM money_movements WHERE kind IN ('invoice','void');

CREATE VIEW credit_postings AS
 SELECT n.* FROM credit_notes n JOIN money_movements m
 ON m.kind='credit' AND m.invoice_id=n.invoice_id AND m.document=n.number;

CREATE VIEW receipt_postings AS
 SELECT payment_id AS id,document AS reference,client_id,day AS received_on,method,
        cash AS amount_cents,CASE WHEN cash>0 THEN 1 ELSE -1 END AS units
 FROM money_movements WHERE kind IN ('payment','reverse');

CREATE VIEW line_postings AS
 SELECT i.client_id,i.issue_date,i.units,l.invoice_id,l.sample_test_id,l.kind,
        i.units*l.quantity AS quantity,i.units*l.amount_cents AS amount_cents
 FROM bill_postings i JOIN invoice_lines l ON l.invoice_id=i.id;

-- A bill for an accepted quote covers the released orders too, including on reissue.
CREATE VIEW billed_work AS
WITH RECURSIVE covered(invoice_id,sample_test_id) AS (
 SELECT invoice_id,sample_test_id FROM invoice_lines WHERE sample_test_id IS NOT NULL
 UNION
 SELECT i.id,t.id FROM invoices i JOIN sample_tests t ON t.quote_id=i.quote_id
 UNION
 SELECT w.invoice_id,w.sample_test_id FROM rebuilt_work w
 UNION
 SELECT i.id,c.sample_test_id FROM invoices i JOIN covered c ON i.reissued_from_id=c.invoice_id
)
SELECT invoice_id,sample_test_id FROM covered;
