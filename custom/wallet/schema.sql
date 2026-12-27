BEGIN;
CREATE ROLE na_receipts LOGIN PASSWORD :'pw' CONNECTION LIMIT 12;
CREATE SCHEMA receipts;
REVOKE ALL ON SCHEMA receipts FROM public;
GRANT USAGE ON SCHEMA receipts TO na_receipts;
SET search_path=receipts,pg_catalog;
CREATE TABLE channels(k text primary key, image bytea, enabled boolean default false, ver int default 0);
INSERT INTO channels(k) VALUES ('wx'),('ali');
CREATE TABLE tiers(price int primary key check(price between 100 and 100000),face int not null check(face between price and 2*price));
INSERT INTO tiers VALUES(500,500),(1000,1000),(3000,3150),(5000,5500),(10000,11500);
CREATE TABLE orders(
 id text primary key,uid bigint not null,uname text not null,channel text references channels(k),ver int not null,
 price int not null,face int not null,quota bigint not null check(quota>0),
 state text not null check(state in ('open','pending','approved','rejected','cancelled','expired')),
 created bigint not null,submitted bigint,paid bigint,ref text,proof bytea,reviewed bigint,reviewer bigint,reason text,dirty boolean default false,
 clientkey text not null,unique(uid,clientkey));
CREATE UNIQUE INDEX active_one ON orders(uid) WHERE state='open';
CREATE UNIQUE INDEX once_payment ON orders(channel,ref) WHERE state IN ('pending','approved');
CREATE INDEX byuser ON orders(uid,created desc);
CREATE TABLE events(ts timestamptz default now(), actor bigint, action text, oid text, detail text);
CREATE TABLE config(k text primary key,v text);
INSERT INTO config VALUES ('contact',''),('version','0');
GRANT SELECT,INSERT,UPDATE ON orders TO na_receipts;
GRANT SELECT,UPDATE ON channels,config TO na_receipts;
GRANT SELECT,INSERT,DELETE ON tiers TO na_receipts;
GRANT INSERT,SELECT ON events TO na_receipts;
CREATE FUNCTION receipts.credit() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,receipts AS $$
BEGIN
IF OLD.state='approved' AND (NEW.state<>OLD.state OR NEW.ref IS DISTINCT FROM OLD.ref OR NEW.uid<>OLD.uid OR NEW.channel<>OLD.channel) THEN RAISE EXCEPTION 'final';END IF;
IF NEW.state='approved' AND OLD.state<>'approved' THEN
 IF OLD.state<>'pending' OR OLD.ref IS NULL OR NEW.reviewer IS NULL OR NEW.reviewer=OLD.uid OR NOT EXISTS(SELECT 1 FROM public.users WHERE id=NEW.reviewer AND role=100 AND status=1 AND deleted_at IS NULL) THEN RAISE EXCEPTION 'bad state';END IF;
 IF OLD.quota<>round(OLD.face::numeric*50000/73) OR OLD.face NOT BETWEEN OLD.price AND 2*OLD.price OR OLD.price NOT BETWEEN 100 AND 100000 THEN RAISE EXCEPTION 'invalid amount'; END IF;
 UPDATE public.users SET quota=quota+OLD.quota WHERE id=OLD.uid AND deleted_at IS NULL AND status=1 AND quota>=0 AND quota+OLD.quota<9007199254740991;
 IF NOT FOUND THEN RAISE EXCEPTION 'user unavailable';END IF;
 INSERT INTO public.logs(user_id,username,created_at,type,content,quota,other)
 VALUES(OLD.uid,OLD.uname,NEW.reviewed,1,'人工核款到账 ¥'||(OLD.face::numeric/100)::numeric(12,2)||' · '||OLD.id,OLD.quota,'{}');
 NEW.dirty:=true;
END IF;
RETURN NEW;
END$$;
REVOKE ALL ON FUNCTION receipts.credit() FROM public;
CREATE TRIGGER receipt_credit BEFORE UPDATE ON orders FOR EACH ROW EXECUTE FUNCTION receipts.credit();
ALTER ROLE na_receipts SET search_path=receipts,pg_catalog;
ALTER ROLE na_receipts SET statement_timeout='6s';
COMMIT;
