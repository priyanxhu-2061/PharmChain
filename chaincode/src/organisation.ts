import { Context, Contract, Returns, Transaction } from 'fabric-contract-api';
import { ALL_ROLES, Organisation, OrgStatus, REGULATOR_MSP, ROLE_BY_MSP, Role } from './model';
import { checkMspId, emit, fail, find, load, requireCaller, save } from './support';

// The label key is public. This only stops junk or oversized values being stored.
function checkLabelKey(key: string): void {
    const pem = /^-----BEGIN PUBLIC KEY-----\r?\n[A-Za-z0-9+/=\r\n]+-----END PUBLIC KEY-----\r?\n?$/;
    if (key !== '' && (key.length > 2000 || !pem.test(key))) {
        fail('INVALID_INPUT', 'labelPublicKey must be empty or a PEM public key');
    }
}

export class OrganisationContract extends Contract {
    constructor() {
        super('OrganisationContract');
    }

    // Creates the first approved organisation. No record exists yet, so only the certificate is checked.
    @Transaction()
    async InitLedger(ctx: Context, labelPublicKey: string): Promise<void> {
        const mspId = ctx.clientIdentity.getMSPID();
        if (mspId !== REGULATOR_MSP) {
            fail('UNAUTHORISED', 'only the regulator can initialise the ledger');
        }
        checkLabelKey(labelPublicKey);
        await this.create(ctx, { mspId, role: 'REGULATOR', status: 'APPROVED', labelPublicKey });
        emit(ctx, 'LedgerInitialised', { mspId });
    }

    @Transaction()
    async RegisterOrganisation(ctx: Context, role: string, labelPublicKey: string): Promise<void> {
        const mspId = ctx.clientIdentity.getMSPID();
        // The regulator is excluded: a PENDING regulator record could never be approved.
        if (mspId === REGULATOR_MSP || ROLE_BY_MSP[mspId] !== role) {
            fail('ROLE_NOT_ALLOWED', `${mspId} cannot register as ${role}`);
        }
        checkLabelKey(labelPublicKey);
        await this.create(ctx, { mspId, role: role as Role, status: 'PENDING', labelPublicKey });
        emit(ctx, 'OrganisationRegistered', { mspId });
    }

    // Also reinstates a suspended organisation.
    @Transaction()
    async ApproveOrganisation(ctx: Context, mspId: string): Promise<void> {
        await this.changeStatus(ctx, mspId, ['PENDING', 'SUSPENDED'], 'APPROVED');
        emit(ctx, 'OrganisationApproved', { mspId });
    }

    @Transaction()
    async SuspendOrganisation(ctx: Context, mspId: string): Promise<void> {
        // Suspending the regulator would leave nobody able to approve anyone.
        await this.changeStatus(ctx, mspId, mspId === REGULATOR_MSP ? [] : ['APPROVED'], 'SUSPENDED');
        emit(ctx, 'OrganisationSuspended', { mspId });
    }

    // Once only: replacing a key would invalidate the labels already printed with it.
    @Transaction()
    async SetLabelKey(ctx: Context, labelPublicKey: string): Promise<void> {
        const org = await requireCaller(ctx, ...ALL_ROLES);
        if (labelPublicKey === '') {
            fail('INVALID_INPUT', 'labelPublicKey must not be empty');
        }
        checkLabelKey(labelPublicKey);
        if (org.labelPublicKey !== '') {
            fail('INVALID_STATE', `${org.mspId} already has a label key`);
        }
        await save<Organisation>(ctx, 'ORG', org.mspId, { ...org, labelPublicKey });
        emit(ctx, 'LabelKeySet', { mspId: org.mspId });
    }

    // Open to every channel member, so no requireCaller.
    @Transaction(false)
    @Returns('string')
    async GetOrganisation(ctx: Context, mspId: string): Promise<string> {
        return JSON.stringify(await this.read(ctx, mspId));
    }

    // Private methods have no @Transaction, so clients cannot call them.
    private async create(ctx: Context, org: Organisation): Promise<void> {
        if (await find(ctx, 'ORG', org.mspId)) {
            fail('ALREADY_EXISTS', `${org.mspId} is already registered`);
        }
        await save(ctx, 'ORG', org.mspId, org);
    }

    private async read(ctx: Context, mspId: string): Promise<Organisation> {
        checkMspId(mspId, 'mspId');
        return load<Organisation>(ctx, 'ORG', mspId);
    }

    private async changeStatus(ctx: Context, mspId: string, from: OrgStatus[], to: OrgStatus): Promise<void> {
        await requireCaller(ctx, 'REGULATOR');
        const org = await this.read(ctx, mspId);
        if (!from.includes(org.status)) {
            fail('INVALID_STATE', `${mspId} is ${org.status} and cannot become ${to}`);
        }
        await save(ctx, 'ORG', mspId, { ...org, status: to });
    }
}
