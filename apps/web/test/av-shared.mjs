import pg from "pg";
import assert from "node:assert/strict";
import {readFileSync,readdirSync} from "node:fs";
import {randomUUID} from "node:crypto";
import {createUser,grantPlatformRole,asUser,slug} from "../../../tests/db/helpers.mjs";
import {exchange} from "../lib/av.ts";

const base="postgres://postgres@127.0.0.1:57439/";
const name="av_"+randomUUID().replaceAll("-","");
const open=async database=>{
 const db=new pg.Client({connectionString:base+database});
 await db.connect();
 return db;
};
const admin=await open("postgres");
assert.match((await admin.query("show data_directory")).rows[0].data_directory,/[/\\]\.testpg-av$/);
await admin.query("create database "+name);
let db=await open(name);
const run=file=>db.query(readFileSync("supabase/"+file,"utf8"));
await run("tests/bootstrap.sql");
const files=readdirSync("supabase/migrations").filter(f=>f.endsWith(".sql")).sort();
const av=files.pop();
assert.equal(av,"20261220000100_connect_av.sql");
for(const file of files) await run("migrations/"+file);
const user=await createUser(db);
await grantPlatformRole(db,user.id,"superadmin");
const org=async label=>asUser(db,user,async c=>(await c.query("select * from core.create_organization($1,$2,true)",[label,slug("av")])).rows[0].id);
const a=await org("CONNECT QA"), b=await org("Control");
const other=await createUser(db);
await asUser(db,user,c=>c.query("select core.add_organization_member($1,$2,'org_admin')",[a,other.email]));
await db.end();
await admin.query("create database "+name+"_backup template "+name);
db=await open(name);
await run("migrations/"+av);
assert.equal((await db.query("select count(*) from pg_class where relnamespace='captia_av'::regnamespace and relkind='r' and relrowsecurity")).rows[0].count,"2");
for(const role of ["anon","authenticated","service_role"]){
 await db.query("set role "+role);
 for(const table of ["device","audit"]){
  await assert.rejects(db.query("select * from captia_av."+table),{code:"42501"});
  await assert.rejects(db.query("delete from captia_av."+table),{code:"42501"});
 }
 await db.query("reset role");
}
console.log("RLS and private schema OK");
// Simulate a privileged backend only in the disposable clone.
await db.query("grant usage on schema core,captia_av to service_role; grant select on core.organizations,core.organization_members to service_role; grant all on all tables in schema captia_av to service_role");
Object.assign(process.env,{VERCEL_ENV:"preview",CAPTIA_STAGING_CONNECT_DATABASE_URL:base+name+"?options=-c%20role%3Dservice_role",CONNECT_TEST_ORG_ID:a,CONNECT_TEST_USER_ID:user.id});
const owner=[a,user.id];
const desk=(action,id,who=owner)=>exchange({action,id},"",who);
const {invite}=await desk("create");
const {secret}=await exchange({action:"claim",invite},"");
const {id}=await exchange({action:"poll"},secret);
for(const who of [[b,user.id],[a,other.id]])
 for(const action of ["create","list","approve","poll","revoke"])
  assert.equal(await desk(action,id,who),null);
assert.equal((await desk("approve",id)).state,"active");
process.env.CONNECT_TEST_ORG_ID=b;
assert.equal(await exchange({action:"poll"},secret),null);
process.env.CONNECT_TEST_ORG_ID=a;
await db.query("update core.organization_members set status='suspended' where organization_id=$1 and user_id=$2",owner);
assert.equal(await exchange({action:"poll"},secret),null);
assert.equal(await desk("create"),null);
console.log("Privileged isolation OK");
await db.end();
await admin.query("create database "+name+"_restore template "+name+"_backup");
db=await open(name+"_restore");
assert.equal((await db.query("select to_regnamespace('captia_av')")).rows[0].to_regnamespace,null);
assert.equal((await db.query("select count(*) from core.organizations where id=any($1)",[[a,b]])).rows[0].count,"2");
await db.end();
await admin.end();
console.log("Local backup and restore OK");
