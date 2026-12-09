import type { RequirementScalar } from '../types/grantly';

const studyLevels: Record<string, string> = {
  school: 'school',
  'school level': 'school',
  diploma: 'diploma',
  'under graduate': 'undergraduate',
  undergraduate: 'undergraduate',
  bachelor: 'undergraduate',
  bachelors: 'undergraduate',
  'post graduate': 'postgraduate',
  postgraduate: 'postgraduate',
  masters: 'postgraduate',
  doctoral: 'doctoral',
  doctorate: 'doctoral',
  phd: 'doctoral',
  other: 'other',
};

const categories: Record<string, string> = {
  general: 'general',
  'general category': 'general',
  obc: 'obc',
  'other backward classes': 'obc',
  sc: 'sc',
  'scheduled caste': 'sc',
  st: 'st',
  'scheduled tribe': 'st',
  ews: 'ews',
  'economically weaker section': 'ews',
  other: 'other',
};

const statesAndTerritories: Record<string, string> = {
  'andaman and nicobar islands': 'Andaman and Nicobar Islands',
  'andhra pradesh': 'Andhra Pradesh',
  'arunachal pradesh': 'Arunachal Pradesh',
  assam: 'Assam',
  bihar: 'Bihar',
  chandigarh: 'Chandigarh',
  chhattisgarh: 'Chhattisgarh',
  'dadra and nagar haveli and daman and diu': 'Dadra and Nagar Haveli and Daman and Diu',
  delhi: 'Delhi',
  goa: 'Goa',
  gujarat: 'Gujarat',
  haryana: 'Haryana',
  'himachal pradesh': 'Himachal Pradesh',
  'jammu and kashmir': 'Jammu and Kashmir',
  jharkhand: 'Jharkhand',
  karnataka: 'Karnataka',
  kerala: 'Kerala',
  ladakh: 'Ladakh',
  lakshadweep: 'Lakshadweep',
  'madhya pradesh': 'Madhya Pradesh',
  maharashtra: 'Maharashtra',
  manipur: 'Manipur',
  meghalaya: 'Meghalaya',
  mizoram: 'Mizoram',
  nagaland: 'Nagaland',
  odisha: 'Odisha',
  orissa: 'Odisha',
  puducherry: 'Puducherry',
  punjab: 'Punjab',
  rajasthan: 'Rajasthan',
  sikkim: 'Sikkim',
  'tamil nadu': 'Tamil Nadu',
  telangana: 'Telangana',
  tripura: 'Tripura',
  'uttar pradesh': 'Uttar Pradesh',
  uttarakhand: 'Uttarakhand',
  uttaranchal: 'Uttarakhand',
  'west bengal': 'West Bengal',
};

function normalizedKey(value: string): string {
  return value.trim().toLocaleLowerCase('en-IN').replace(/\s+/g, ' ');
}

export function normalizeRequirementValue(field: string, value: RequirementScalar): RequirementScalar {
  if (typeof value !== 'string') return value;
  const key = normalizedKey(value);
  if (field === 'level') return studyLevels[key] ?? key;
  if (field === 'category') return categories[key] ?? key;
  if (field === 'state') return statesAndTerritories[key] ?? key;
  return key;
}

export function normalizeIndianCurrency(value: string): string | null {
  const key = normalizedKey(value).replace(/[.]/g, '');
  if (['inr', '₹', 'rs', 'rs.', 'rupee', 'rupees', 'indian rupee', 'indian rupees'].includes(key)) {
    return 'INR';
  }
  return null;
}
