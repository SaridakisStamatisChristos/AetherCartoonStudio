// Read-only adapter for the exact trusted ACE checkout. No user executable input.
import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
const root=resolve(process.argv[2]);
const load=name=>import(pathToFileURL(resolve(root,'foundry',name)).href);
const read=name=>JSON.parse(readFileSync(resolve(root,'foundry/collections',name),'utf8'));
const {loadTrusted}=await load('b11-trusted.mjs');
const {canonical,sha256}=await load('core.mjs');
const {foundry}=loadTrusted();
const {validateSpeciesPreset,speciesCatalog}=await load('b8-species.mjs');
const {validateMechanical,mechanicalCatalog}=await load('b82-mechanics.mjs');
const {pinVisual}=await load('b116-look.mjs');
const {environmentCatalog,getEnvironment,getEnvironmentProp,validateEnvironmentSelection}=await load('b9-catalog.mjs');
const {cameraCatalog}=await load('b10-camera.mjs');
const {catalog:visualCatalog}=await load('b72-assets.mjs');
const coreRows=read('b7-people.json');
const coreById=new Map(coreRows.map(x=>[x.characterId,foundry.validate(x)]));
const people=[...coreById.values()].map(definition=>({
  pin:{kind:'core',characterId:definition.characterId,revision:definition.revision,
       digest:sha256(canonical(definition)),definition},
  species:definition.species,actions:definition.capabilities.actions,
  tags:definition.acting.tags,slots:definition.capabilities.slots,speech:definition.family==='human',
  label:definition.displayName
}));
const looks=read('b72-pilots.json').map(({characterId,selection})=>{
  const base=coreById.get(characterId);
  if(!base)throw Error('missing visual base');
  const pin=pinVisual(foundry,{family:'human',base,selection});
  return {pin,species:base.species,actions:base.capabilities.actions,tags:base.acting.tags,
          slots:base.capabilities.slots,speech:true,label:base.displayName};
});
const animals=read('b8-pilots.json').map(input=>{
  const definition=validateSpeciesPreset(input);
  const p=speciesCatalog().find(x=>x.speciesId===definition.speciesId&&x.digest===definition.profileDigest);
  if(!p)throw Error('species profile missing');
  return {pin:{kind:'species',characterId:definition.id,revision:definition.revision,
    digest:sha256(canonical(definition)),definition},species:definition.speciesId,
    actions:p.capabilities,tags:[p.motionFamily],slots:p.attachmentPoints,speech:false,label:definition.displayName};
});
const mechanical=read('b82-mechanics.json').presets.map(input=>{
  const definition=validateMechanical(input);
  const p=mechanicalCatalog().find(x=>x.id===definition.profile&&x.profileDigest===definition.profileDigest);
  if(!p)throw Error('mechanical profile missing');
  return {pin:{kind:'mechanical',characterId:definition.id,revision:1,
    digest:sha256(canonical(definition)),definition},species:definition.profile,
    actions:p.actions,tags:[p.locomotion],slots:p.anchors,speech:false,label:definition.name};
});
const world=environmentCatalog();
const env=world.environments.map(x=>({...x,geometry:getEnvironment(x.id)}));
const characters=[...people,...looks,...animals,...mechanical];
// Python admits the bounded data grammar; native ACE validators remain the
// authority for all parameters. No paths/code/import names are taken from data.
const requests=JSON.parse(readFileSync(0,'utf8')||'[]');
for(const q of requests){
  let pin,base;
  if(q.mode==='seeded'){
    if(characters.some(r=>r.pin.characterId===q.character_id))throw Error('variant identity already exists');
    const definition=foundry.generate({seed:q.seed,characterId:q.character_id,displayName:q.label});
    pin={kind:'core',characterId:definition.characterId,revision:definition.revision,digest:sha256(canonical(definition)),definition};
    base=definition;
  }else{
    const prior=characters.find(r=>r.pin.digest===q.base_sha256);
    if(!prior||prior.pin.kind!=='core'||prior.species!=='human')throw Error('variant requires catalog core human');
    base=prior.pin.definition;
    if(q.mode==='wardrobe'){
      const definition=foundry.withWardrobe({...base,revision:base.revision+1},q.wardrobe);
      pin={kind:'core',characterId:definition.characterId,revision:definition.revision,digest:sha256(canonical(definition)),definition};
    }else if(q.mode==='visual'){
      pin=pinVisual(foundry,{family:'human',base,selection:q.selection});
    }else throw Error('unsupported variant');
  }
  if(characters.some(r=>r.pin.digest===pin.digest))throw Error('duplicate variant');
  characters.push({pin,species:base.species,actions:base.capabilities.actions,tags:base.acting.tags,
                   slots:base.capabilities.slots,speech:true,label:base.displayName});
}
// Catalog functions are the authoritative executable exports, checked against
// tracked checkout bytes by the Studio caller before importing this adapter.
process.stdout.write(JSON.stringify({schema_version:1,characters,
  environments:env,props:world.props.map(p=>({...p,geometry:getEnvironmentProp(p.id)})),cameras:cameraCatalog(),wardrobe:visualCatalog()}));
