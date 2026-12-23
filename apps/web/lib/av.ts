import {createHash,randomBytes,createHmac} from "node:crypto";
import {Pool} from "pg";
const token=()=>randomBytes(32).toString("hex");
const hash=(v:string)=>createHash("sha256").update(v).digest("hex");
let pool:Pool;
const uuid=/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/;
// Only validated UUIDs from server configuration enter this SQL fragment.
function previewScope(owner?:[string,string]){
 if(process.env.VERCEL_ENV==="production") throw Error("disabled");
 if(process.env.VERCEL_ENV!=="preview") return "true";
 const org=process.env.CONNECT_TEST_ORG_ID, actor=process.env.CONNECT_TEST_USER_ID;
 if(!org || !actor || !uuid.test(org) || !uuid.test(actor) ||
    (owner && (owner[0]!==org || owner[1]!==actor))) return "";
 return "org='"+org+"' and actor='"+actor+"' and exists ("+
   "select 1 from core.organization_members m join core.organizations o on o.id=m.organization_id "+
   "where m.user_id='"+actor+"' and o.id='"+org+"' and m.status='active' and o.status='active')";
}
export async function exchange(b:Record<string,string>,cookie:string,owner?:[string,string]) {
 const scope=previewScope(owner);
 if(!scope)return null;
 const connectionString=process.env.VERCEL_ENV==="preview" ? process.env.CAPTIA_STAGING_CONNECT_DATABASE_URL : process.env.CONNECT_DATABASE_URL;
 if(!connectionString) throw Error("disabled");
 pool??=new Pool({connectionString,max:3,connectionTimeoutMillis:4000});
 const {action,id,generation,sdp}=b;
 if(owner && action==="create"){
   const invite=token();
   const created=await pool.query("insert into captia_av.device(org,actor,invite) select org,actor,$3 from (values ($1::uuid,$2::uuid)) as input(org,actor) where "+scope,[...owner,hash(invite)]);
   if(!created.rowCount)return null;
   return {invite};
 }
 if(owner && action==="list"){
   return {devices:(await pool.query("select id,state,generation,answer is not null as answered from captia_av.device where org=$1 and actor=$2 and state in ('pending','active') and expires>now() and "+scope,owner)).rows};
 }
 if(!owner && action==="claim" && b.invite?.length===64){
   const secret=token();
   const r=await pool.query("update captia_av.device set secret=$2,invite=null,state='pending' where invite=$1 and expires>now() and state='new' and "+scope,[hash(b.invite),hash(secret)]);
   return r.rowCount?{secret}:null;
 }
 let sql="select * from captia_av.device";
 const args=owner?[...owner,id!]:[hash(cookie)];
 let where=owner?"org=$1 and actor=$2 and id=$3":"secret=$1";
 if(owner && action==="approve"){
   await pool.query("update captia_av.device set slot=null,state='expired',secret=null,offer=null,answer=null where org=$1 and actor=$2 and expires<=now() and slot is not null and "+scope,owner);
   sql=`update captia_av.device set state='active',expires=now()+interval '30 days',
     slot=(select n from generate_series(1,8) n where not exists
      (select 1 from captia_av.device where org=$1 and actor=$2 and slot=n) limit 1)`;
   where+=" and state='pending'";
 }else if(owner && action==="revoke"){
   sql="update captia_av.device set state='revoked',secret=null,slot=null,offer=null,answer=null";
 }else if(owner && action==="offer" && generation && sdp){
   sql="update captia_av.device set generation=$4,offer=$5,answer=null";
   args.push(generation,sdp);
   where+=" and state='active'";
 }else if(!owner && action==="restart" && generation){
   sql="update captia_av.device set generation=null,offer=null,answer=null";
   args.push(generation);
   where+=" and generation=$2 and state='active'";
 }else if(!owner && action==="answer" && generation && sdp){
   sql="update captia_av.device set answer=$3";
   args.push(generation,sdp);
   where+=" and generation=$2 and state='active'";
 }else if(action!=="poll") return null;
 const d=(await pool.query(sql+" where "+where+" and "+scope+" and expires>now() and state in ('active','pending')"+(action==="poll"?"":" returning *"),args)).rows[0];
 if(!d)return null;
 const iceServers=[];
 if(d.state==="active"){
   iceServers.push({urls:process.env.CONNECT_STUN || "stun:stun.cloudflare.com:3478"});
   const key=process.env.CONNECT_TURN_SECRET,urls=process.env.CONNECT_TURN;
   if(key && urls){
     const username=Math.floor(Date.now()/1000)+3600+":"+d.id;
     iceServers.push({urls:urls.split(","),username,credential:createHmac("sha1",key).update(username).digest("base64")});
   }
 }
 let secret:string|undefined;
 if(!owner && action==="poll" && d.state==="active" && d.expires.getTime()<Date.now()+20*86400000){
   const next=token();
   const changed=await pool.query("update captia_av.device set secret=$2,expires=now()+interval '30 days' where secret=$1 and state='active' and expires>now() and "+scope,[hash(cookie),hash(next)]);
   if(!changed.rowCount)return null;
   secret=next;
 }
 return {secret,id:d.id,state:d.state,generation:d.generation,sdp:owner?d.answer:d.offer,iceServers};
}
