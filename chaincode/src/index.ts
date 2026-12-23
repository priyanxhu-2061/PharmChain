import { type Contract } from 'fabric-contract-api';
import { OrganisationContract } from './organisation';

export const contracts: typeof Contract[] = [OrganisationContract];
