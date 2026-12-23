import { type Contract } from 'fabric-contract-api';
import { MedicineContract } from './medicine';
import { OrganisationContract } from './organisation';

export const contracts: typeof Contract[] = [OrganisationContract, MedicineContract];
