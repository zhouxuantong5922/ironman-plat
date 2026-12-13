import { useTranslation } from '@nocobase/i18n/client';
import {
  ArrowRightIcon,
  BotIcon,
  CheckIcon,
  CopyIcon,
  DatabaseIcon,
  FolderKanbanIcon,
  GitBranchIcon,
  GraduationCapIcon,
  LayoutDashboardIcon,
  MessageSquareTextIcon,
  ShieldCheckIcon,
  SparklesIcon,
  WorkflowIcon,
} from 'lucide-react';
import { type ReactElement, useState } from 'react';
import { Link } from 'react-router';

import { PageContainer } from '#components/page-container';
import { Button } from '#components/ui/button';
import {
  Card,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from '#components/ui/card';

import { CAPABILITIES, type Capability } from './capabilities.js';
import { PromptDialog } from './prompt-dialog.js';
import { useCopy } from './use-copy.js';

const STEPS = ['describe', 'build', 'review'] as const;

const PORTAL_MODULES = [
  {
    key: 'syncYs',
    to: '/sync',
    titleKey: 'navigation.syncYs',
    hint: 'YS 同步水位 · 只读合同/采购/工时镜像（Mock 离线可测）',
    icon: DatabaseIcon,
    badge: '本期已实现',
  },
  {
    key: 'dhDevTasks',
    to: '/digital-human/dev-tasks',
    titleKey: 'navigation.dhDevTasks',
    hint: '派发 Git 分支开发任务至本机 Runner（Antigravity / Claude）',
    icon: GitBranchIcon,
    badge: '本期已实现',
  },
  {
    key: 'cockpit',
    to: '/cockpit',
    titleKey: 'navigation.cockpit',
    hint: '千万级现金流推演 · 单合同全口径毛利 · 红黄绿预警',
    icon: LayoutDashboardIcon,
    badge: '架构就绪',
  },
  {
    key: 'engDrawings',
    to: '/eng/drawings',
    titleKey: 'navigation.engDrawings',
    hint: 'NAS 7 级目录 · 30s 水印预览 · 十年项目追溯包',
    icon: FolderKanbanIcon,
    badge: '架构就绪',
  },
  {
    key: 'flowTracking',
    to: '/flow/tracking',
    titleKey: 'navigation.flowTracking',
    hint: '催办点卡 · BOM 集中采购草稿 · 四段式写回 YS',
    icon: WorkflowIcon,
    badge: '架构就绪',
  },
  {
    key: 'dhHub',
    to: '/digital-human',
    titleKey: 'navigation.dhHub',
    hint: '四大数字员工双域隔离 · 储能方案库 · FDE 痛点申报',
    icon: BotIcon,
    badge: '架构就绪',
  },
  {
    key: 'engSop',
    to: '/eng/sop',
    titleKey: 'navigation.engSop',
    hint: 'Top5 易错工序 3D 视频 · 3 题必考 · 电子签名解锁',
    icon: GraduationCapIcon,
    badge: '架构就绪',
  },
  {
    key: 'assetsAudit',
    to: '/assets/audit',
    titleKey: 'navigation.assetsAudit',
    hint: '终端/PDA 盘点 · 企业 IM 入离职同步与安全审计日志',
    icon: ShieldCheckIcon,
    badge: '架构就绪',
  },
] as const;

export default function HomePage(): ReactElement {
  const { t } = useTranslation();
  const [selected, setSelected] = useState<Capability>();
  const [open, setOpen] = useState(false);
  // Changes on every opening, so the dialog remounts and drops the edits of the previous one.
  const [openCount, setOpenCount] = useState(0);

  const openCapability = (capability: Capability): void => {
    setSelected(capability);
    setOpenCount((count) => count + 1);
    setOpen(true);
  };

  return (
    <PageContainer>
      <AgentIntro />
      <PortalQuickSection />
      <section
        aria-labelledby='home-capabilities'
        className='flex flex-col gap-4'
      >
        <div className='flex flex-col gap-1'>
          <h2 id='home-capabilities' className='text-base font-medium'>
            {t('home.capabilitiesTitle')}
          </h2>
          <p className='text-sm text-muted-foreground'>
            {t('home.capabilitiesDescription')}
          </p>
        </div>
        <ul className='grid gap-4 sm:grid-cols-2 xl:grid-cols-3'>
          {CAPABILITIES.map((capability) => (
            <li key={capability.id} className='flex'>
              <CapabilityCard
                capability={capability}
                onOpen={() => openCapability(capability)}
              />
            </li>
          ))}
        </ul>
      </section>
      {selected ? (
        <PromptDialog
          key={openCount}
          capability={selected}
          open={open}
          onOpenChange={setOpen}
        />
      ) : null}
    </PageContainer>
  );
}

function PortalQuickSection(): ReactElement {
  const { t } = useTranslation();
  return (
    <section
      aria-labelledby='portal-quick-launch'
      className='flex flex-col gap-4'
    >
      <div className='flex flex-col gap-1'>
        <h2 id='portal-quick-launch' className='text-base font-medium'>
          {t('portal.quickLaunchTitle')}
        </h2>
        <p className='text-sm text-muted-foreground'>
          {t('portal.quickLaunchDescription')}
        </p>
      </div>
      <ul className='grid gap-4 sm:grid-cols-2 xl:grid-cols-4'>
        {PORTAL_MODULES.map((item) => {
          const Icon = item.icon;
          return (
            <li key={item.key} className='flex'>
              <Link
                to={item.to}
                className='group flex w-full rounded-xl text-left outline-none focus-visible:ring-3 focus-visible:ring-ring/50'
              >
                <Card className='w-full transition-[translate,box-shadow,background-color] duration-200 ease-out group-hover:-translate-y-0.5 group-hover:bg-hover group-hover:shadow-md motion-reduce:transition-none motion-reduce:group-hover:translate-y-0'>
                  <CardHeader className='gap-3'>
                    <div className='flex items-center justify-between'>
                      <span className='flex size-9 items-center justify-center rounded-lg bg-primary/5 text-primary'>
                        <Icon className='size-4' aria-hidden />
                      </span>
                      <span className='rounded-full border border-border bg-muted px-2 py-0.5 text-[11px] text-muted-foreground'>
                        {item.badge}
                      </span>
                    </div>
                    <div className='flex flex-col gap-1'>
                      <CardTitle className='text-base'>
                        {t(item.titleKey)}
                      </CardTitle>
                      <CardDescription className='leading-5'>
                        {item.hint}
                      </CardDescription>
                    </div>
                  </CardHeader>
                  <CardFooter className='mt-auto justify-between text-xs text-muted-foreground group-hover:text-foreground'>
                    {t('portal.openModule')}
                    <ArrowRightIcon className='size-3.5' aria-hidden />
                  </CardFooter>
                </Card>
              </Link>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** The first part of the page: development here happens by asking a coding agent, which the steps and sample show. */
function AgentIntro(): ReactElement {
  const { t } = useTranslation();
  const { copied, copy } = useCopy();
  const example = t('home.example.text');

  return (
    <section className='grid gap-8 rounded-2xl border border-border bg-linear-to-br from-primary/5 via-card to-card p-6 md:p-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:items-center'>
      <div className='flex flex-col gap-6'>
        <div className='flex flex-col gap-4'>
          <p className='flex items-center gap-2 text-sm font-medium text-primary'>
            <SparklesIcon className='size-4' aria-hidden />
            {t('home.platform')}
          </p>
          <h1 className='font-heading text-3xl font-semibold tracking-[-0.035em] text-balance md:text-4xl'>
            {t('home.title')}
          </h1>
          <p className='text-base leading-7 text-muted-foreground'>
            {t('home.description')}
          </p>
        </div>
        <ol className='flex flex-col gap-3'>
          {STEPS.map((step, index) => (
            <li key={step} className='flex gap-3'>
              <span className='flex size-6 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-medium text-primary'>
                {index + 1}
              </span>
              <div className='flex flex-col gap-0.5'>
                <span className='text-sm font-medium'>
                  {t(`home.steps.${step}.title`)}
                </span>
                <span className='text-sm text-muted-foreground'>
                  {t(`home.steps.${step}.description`)}
                </span>
              </div>
            </li>
          ))}
        </ol>
      </div>
      <figure className='flex flex-col overflow-hidden rounded-xl border border-primary/10 bg-card shadow-sm'>
        <figcaption className='flex items-center justify-between gap-2 border-b border-primary/10 px-4 py-2.5'>
          <span className='flex items-center gap-2 text-sm font-medium'>
            <MessageSquareTextIcon
              className='size-4 text-primary'
              aria-hidden
            />
            {t('home.example.title')}
          </span>
          <Button
            variant='ghost'
            size='sm'
            onClick={() => {
              copy(example);
            }}
          >
            {copied ? (
              <CheckIcon data-icon='inline-start' />
            ) : (
              <CopyIcon data-icon='inline-start' />
            )}
            {copied ? t('home.prompt.copiedShort') : t('home.prompt.copy')}
          </Button>
        </figcaption>
        <p className='bg-primary/5 px-4 py-4 text-sm leading-7 whitespace-pre-line'>
          {example}
        </p>
        <p className='border-t border-primary/10 px-4 py-2.5 text-xs text-muted-foreground'>
          {t('home.example.hint')}
        </p>
      </figure>
    </section>
  );
}

function CapabilityCard({
  capability,
  onOpen,
}: {
  readonly capability: Capability;
  readonly onOpen: () => void;
}): ReactElement {
  const { t } = useTranslation();
  const prefix = `home.capabilities.${capability.id}`;
  const Icon = capability.icon;

  return (
    <button
      type='button'
      onClick={onOpen}
      className='group flex w-full cursor-pointer rounded-xl text-left outline-none focus-visible:ring-3 focus-visible:ring-ring/50'
    >
      <Card className='w-full transition-[translate,box-shadow,background-color] duration-200 ease-out group-hover:-translate-y-0.5 group-hover:bg-hover group-hover:shadow-md motion-reduce:transition-none motion-reduce:group-hover:translate-y-0'>
        <CardHeader className='gap-3'>
          <span className='flex size-9 items-center justify-center rounded-lg bg-primary/5 text-primary ring-1 ring-transparent transition-[background-color,box-shadow] duration-200 ease-out group-hover:bg-primary/10 group-hover:ring-border motion-reduce:transition-none'>
            <Icon
              className='size-4 transition-transform duration-200 ease-out group-hover:scale-110 motion-reduce:transition-none'
              aria-hidden
            />
          </span>
          <div className='flex flex-col gap-1'>
            <CardTitle>{t(`${prefix}.title`)}</CardTitle>
            <CardDescription className='leading-6'>
              {t(`${prefix}.description`)}
            </CardDescription>
          </div>
        </CardHeader>
        <CardFooter className='mt-auto justify-between text-sm text-muted-foreground transition-colors duration-200 ease-out group-hover:text-foreground'>
          {t('home.viewPrompts', { count: capability.prompts.length })}
          <ArrowRightIcon
            className='size-4 transition-transform duration-200 ease-out group-hover:translate-x-1 motion-reduce:transition-none'
            aria-hidden
          />
        </CardFooter>
      </Card>
    </button>
  );
}
