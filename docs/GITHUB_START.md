# Как перенести проект в GitHub

Подключение аккаунта GitHub в ChatGPT позволяет работать с кодом и Pull Request в **существующих** репозиториях. Для первого шага создайте пустой репозиторий в GitHub.

1. Откройте https://github.com/new.
2. Название: `practicum-school-assignments` (или другое, если есть предпочтение).
3. Видимость: **Private**, пока не согласовано предоставление доступа Волкову.
4. **Не** включайте `Add a README file`, `.gitignore` или лицензию: они уже есть в проекте.
5. Скопируйте URL вида `https://github.com/ACCOUNT/practicum-school-assignments.git`.

Если проект уже находится в локальном Git-репозитории с первым коммитом:

```bash
git remote add origin https://github.com/ACCOUNT/practicum-school-assignments.git
git push -u origin main
git push -u origin feature/assignment-search
```

Для новых локальных коммитов установите **своё** имя и почту в Git (не копируйте чужие данные):

```bash
git config user.name "YOUR_GITHUB_NAME"
git config user.email "YOUR_VERIFIED_GITHUB_EMAIL"
```

После публикации первая настоящая ветка `feature/assignment-search` уже будет готова к Pull Request в `main`: в ней находится поиск заданий и фильтрация по предметам с тестами. Затем создадим Issues и следующие feature-ветки. Не нужно создавать пустые PR или мусорные коммиты ради требований.

Если репозиторий частный, преподавателю потребуется доступ; публичная публикация — отдельное решение владельца.
