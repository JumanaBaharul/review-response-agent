from alembic import op

revision = "guard_001"
down_revision = None


def upgrade():
    op.execute("""
 create table actors(actor text primary key,t text not null, password text not null,roles jsonb not null, unique(t,actor));
 create table sessions(token text primary key,actor text references actors,csrf text,expires timestamptz);
 create table attempts(ip text, at timestamptz default now());
 create table brands(t text,b text,profile jsonb not null,primary key(t,b));
 create table stores(t text,b text,s text,profile jsonb not null,primary key(t,b,s),foreign key(t,b) references brands);
 create table grants(t text,b text,s text,actor text,primary key(t,b,s,actor),foreign key(t,b,s) references stores,foreign key(t,actor) references actors(t,actor));
 create table mutations(t text,actor text,path text,k text,digest text,result jsonb,at timestamptz default now(),primary key(t,actor,path,k));
 create table reviews(t text,b text,s text,source text,rid text,rev int,ref text,digest text,body jsonb,primary key(t,b,s,source,rid,rev),unique(t,b,s,ref,rev),foreign key(t,b,s) references stores);
 create table jobs(t text,b text,s text,id text primary key,trace text,actor text,status text,created timestamptz default now(),snapshot jsonb,unique(t,b,s,id),foreign key(t,b,s) references stores);
 create table results(t text,b text,s text,id text primary key,ref text,rev int,version text,body jsonb,created timestamptz default now(),unique(t,b,s,id),foreign key(t,b,s,ref,rev) references reviews(t,b,s,ref,rev));
 create table memory(seq bigserial primary key,t text,b text,s text,id text,revision int,model text,phrase text,embedding vector(384),eligible boolean,foreign key(t,b,s) references stores);
 create index history on memory(t,b,s,model);
 create table lineage(id text references results,revision int,body jsonb,primary key(id,revision));
 create table receipts(t text,b text,s text,ref text,id text references results,revision int,actor text,digest text,at timestamptz default now(),primary key(t,b,s,ref));
  create table tasks(t text,b text,s text,job text,n int,ref text,rev int,status text,result text,error jsonb,context jsonb default '{}',attempt int default 0,due timestamptz default now(),primary key(job,n),foreign key(t,b,s,job) references jobs(t,b,s,id),foreign key(t,b,s,ref,rev) references reviews(t,b,s,ref,rev),foreign key(t,b,s,result) references results(t,b,s,id));
 create index queue on tasks(status,due);
 create table quota(at timestamptz default clock_timestamp(),until_time timestamptz,tokens int);
 create table events(t text,actor text,path text,trace text,detail jsonb,at timestamptz default now());
 """)


def downgrade():
    raise RuntimeError("Restore backup to revert initial schema")
